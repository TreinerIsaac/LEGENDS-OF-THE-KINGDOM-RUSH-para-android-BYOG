using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace LOKByog
{
    public static class ByogPatcher
    {
        private const int BuildTargetAndroid = 13;

        [DllImport("byogpatcher", EntryPoint = "byog_report_progress", CallingConvention = CallingConvention.Cdecl)]
        private static extern void NativeReportProgress(int percent, string message);

        private static bool _hasProgressCallback = true;

        private static void Report(Action<int, string> cb, int pct, string msg)
        {
            if (cb != null) cb(pct, msg);
            if (_hasProgressCallback)
            {
                try { NativeReportProgress(pct, msg); }
                catch (DllNotFoundException) { _hasProgressCallback = false; }
                catch (EntryPointNotFoundException) { _hasProgressCallback = false; }
            }
        }

        public static int Main(string[] args)
        {
            if (args.Length < 4)
            {
                Console.Error.WriteLine("Usage: ByogPatcher <pcDataDir> <byogBaseDir> <outputObbPath> <buildId>");
                return 2;
            }
            Run(args[0], args[1], args[2], args[3], (pct, msg) => Console.WriteLine("[" + pct + "%] " + msg));
            return 0;
        }

        // Entrypoint called directly via Mono embedding JNI (returns 0 on success, throws/prints on failure)
        public static void RunFromNative(string pcDataDir, string byogBaseDir, string outputObbPath, string buildId)
        {
            Run(pcDataDir, byogBaseDir, outputObbPath, buildId, null);
        }

        public static void Run(string pcDataDir, string byogBaseDir, string outputObbPath, string buildId, Action<int, string> progress)
        {
            string workDir = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(outputObbPath)), "_work_" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(workDir);
            string tmpObb = outputObbPath + ".tmp";

            try
            {
                Report(progress, 2, "Loading BYOG schemas and compiled Android shaders...");
                var schemaPack = SchemaPack.Load(Path.Combine(byogBaseDir, "byog_schema.bin"));

                TypeTreeNode shaderNodes;
                var androidShaders = CollectAndroidShaders(byogBaseDir, workDir, schemaPack.CommonStrings, out shaderNodes);
                Report(progress, 10, "Loaded " + androidShaders.Count + " compiled Android shaders.");

                // 1. Patch Managed assemblies
                Report(progress, 15, "Copying and patching Managed assemblies (Mono.Cecil)...");
                string outManaged = Path.Combine(workDir, "Managed");
                IlPatcher.PrepareAndPatchManaged(
                    Path.Combine(pcDataDir, "Managed"),
                    Path.Combine(byogBaseDir, "Managed"),
                    outManaged);

                // 2. Patch globalgamemanagers & ScriptingAssemblies.json
                Report(progress, 22, "Patching globalgamemanagers and ScriptingAssemblies.json...");
                string outGgm = Path.Combine(workDir, "globalgamemanagers");
                string targetUnityVersion = PatchGlobalGameManagers(
                    Path.Combine(pcDataDir, "globalgamemanagers"),
                    Path.Combine(byogBaseDir, "globalgamemanagers"),
                    outGgm,
                    schemaPack,
                    workDir);

                string outSa = Path.Combine(workDir, "ScriptingAssemblies.json");
                PatchScriptingAssemblies(
                    Path.Combine(pcDataDir, "ScriptingAssemblies.json"),
                    Path.Combine(byogBaseDir, "ScriptingAssemblies.json"),
                    outSa);

                // 3. Open OBB ZIP (STORED / NoCompression!) and stream everything inside cleanly
                if (File.Exists(tmpObb)) File.Delete(tmpObb);
                Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(outputObbPath)));

                using (var zip = new StoredZipWriter(tmpObb))
                {
                    // Marker entry checked by Unity VerifyAndMountObb
                    zip.AddBytes("assets/" + buildId, new byte[0]);

                    // Core clean Unity files
                    foreach (var dllPath in Directory.GetFiles(outManaged, "*.dll"))
                        zip.AddFile("assets/bin/Data/Managed/" + Path.GetFileName(dllPath), dllPath);

                    zip.AddFile("assets/bin/Data/Resources/unity_builtin_extra", Path.Combine(byogBaseDir, "Resources", "unity_builtin_extra"));
                    zip.AddFile("assets/bin/Data/unity default resources", Path.Combine(byogBaseDir, "unity default resources"));
                    string bootCfg = Path.Combine(byogBaseDir, "boot.config");
                    if (File.Exists(bootCfg)) zip.AddFile("assets/bin/Data/boot.config", bootCfg);

                    zip.AddFile("assets/bin/Data/globalgamemanagers", outGgm);
                    zip.AddFile("assets/bin/Data/ScriptingAssemblies.json", outSa);

                    // Unmodified PC binary blobs (.resS, .resource, RuntimeInitializeOnLoads.json, level1+)
                    foreach (var srcPath in Directory.GetFiles(pcDataDir))
                    {
                        string name = Path.GetFileName(srcPath);
                        if (name == "boot.config" || name == "unity default resources" || name == "level0") continue;
                        if (name.EndsWith(".resS", StringComparison.Ordinal) ||
                            name.EndsWith(".resource", StringComparison.Ordinal) ||
                            name == "RuntimeInitializeOnLoads.json" ||
                            name.StartsWith("level", StringComparison.Ordinal))
                        {
                            zip.AddFile("assets/bin/Data/" + name, srcPath);
                        }
                    }

                    // Patch main .assets files
                    string[] assetNames = { "globalgamemanagers.assets", "resources.assets", "sharedassets0.assets", "level0" };
                    for (int i = 0; i < assetNames.Length; i++)
                    {
                        string fn = assetNames[i];
                        string srcAsset = Path.Combine(pcDataDir, fn);
                        if (!File.Exists(srcAsset)) continue;

                        Report(progress, 28 + i * 5, "Converting " + fn + "...");
                        string dstAsset = Path.Combine(workDir, fn);
                        PatchSerializedAssetFile(
                            srcAsset, dstAsset, fn, fn == "resources.assets",
                            pcDataDir, null, targetUnityVersion,
                            schemaPack, shaderNodes, androidShaders, workDir);
                        zip.AddFile("assets/bin/Data/" + fn, dstAsset);
                        File.Delete(dstAsset);
                    }

                    // 4. Patch AssetBundles -> assets/AssetBundles/Android/
                    string pcBundlesDir = Path.Combine(pcDataDir, "StreamingAssets", "AssetBundles", "Windows");
                    string winManifest = Path.Combine(pcBundlesDir, "Windows");
                    if (File.Exists(winManifest))
                        zip.AddFile("assets/AssetBundles/Android/Android", winManifest);

                    var bundleFiles = new List<string>();
                    foreach (var p in Directory.GetFiles(pcBundlesDir))
                    {
                        string name = Path.GetFileName(p);
                        if (name == "Windows" || name == "Windows.manifest" || name == "buildlogtep.json" || name.EndsWith(".manifest", StringComparison.Ordinal))
                            continue;
                        bundleFiles.Add(p);
                    }
                    bundleFiles.Sort(StringComparer.Ordinal);

                    for (int i = 0; i < bundleFiles.Count; i++)
                    {
                        string bp = bundleFiles[i];
                        string bName = Path.GetFileName(bp);
                        int pct = 48 + (int)(48.0 * i / Math.Max(1, bundleFiles.Count));
                        Report(progress, pct, "Converting AssetBundle: " + bName + "...");

                        string outBundle = Path.Combine(workDir, "bundle_" + bName);
                        PatchBundle(bp, outBundle, bName, targetUnityVersion, schemaPack, shaderNodes, androidShaders, workDir);
                        zip.AddFile("assets/AssetBundles/Android/" + bName, outBundle);
                        File.Delete(outBundle);
                    }
                    zip.Finish();
                }

                Report(progress, 98, "Finalizing OBB archive...");
                if (File.Exists(outputObbPath)) File.Delete(outputObbPath);
                File.Move(tmpObb, outputObbPath);
                Report(progress, 100, "Conversion complete!");
            }
            finally
            {
                if (File.Exists(tmpObb)) { try { File.Delete(tmpObb); } catch { } }
                if (Directory.Exists(workDir)) { try { Directory.Delete(workDir, true); } catch { } }
            }
        }

        private sealed class StoredZipWriter : IDisposable
        {
            private sealed class ZipEntryMeta
            {
                public byte[] NameBytes;
                public uint Crc32;
                public uint Size;
                public uint LocalHeaderOffset;
            }

            private static readonly uint[] CrcTable = BuildCrcTable();
            private readonly FileStream _fs;
            private readonly BinaryWriter _bw;
            private readonly List<ZipEntryMeta> _entries = new List<ZipEntryMeta>();
            private bool _finished;

            public StoredZipWriter(string path)
            {
                _fs = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
                _bw = new BinaryWriter(_fs, Encoding.UTF8, true);
            }

            private static uint[] BuildCrcTable()
            {
                uint[] t = new uint[256];
                for (uint i = 0; i < 256; i++)
                {
                    uint c = i;
                    for (int k = 0; k < 8; k++)
                        c = (c & 1) != 0 ? (0xEDB88320u ^ (c >> 1)) : (c >> 1);
                    t[i] = c;
                }
                return t;
            }

            private static uint UpdateCrc(uint crc, byte[] buf, int off, int len)
            {
                uint c = crc ^ 0xFFFFFFFFu;
                for (int i = 0; i < len; i++)
                    c = CrcTable[(c ^ buf[off + i]) & 0xFF] ^ (c >> 8);
                return c ^ 0xFFFFFFFFu;
            }

            public void AddBytes(string entryName, byte[] data)
            {
                using (var ms = new MemoryStream(data, false))
                    AddStream(entryName, ms, (uint)data.Length);
            }

            public void AddFile(string entryName, string filePath)
            {
                long len = new FileInfo(filePath).Length;
                if (len > uint.MaxValue) throw new NotSupportedException("Entry exceeds 4GB ZIP limit: " + entryName);
                using (var fs = new FileStream(filePath, FileMode.Open, FileAccess.Read, FileShare.Read))
                    AddStream(entryName, fs, (uint)len);
            }

            private void AddStream(string entryName, Stream src, uint size)
            {
                byte[] nameBytes = Encoding.UTF8.GetBytes(entryName.Replace('\\', '/'));
                uint localOff = checked((uint)_fs.Position);

                // Local file header (30 bytes + name) - always method 0 (STORED), UTF-8 flag 0x0800
                _bw.Write(0x04034B50u);
                _bw.Write((ushort)20);
                _bw.Write((ushort)0x0800);
                _bw.Write((ushort)0); // compression = STORED
                _bw.Write((ushort)0);
                _bw.Write((ushort)0);
                long crcAndSizesPos = _fs.Position;
                _bw.Write(0u); // crc placeholder
                _bw.Write(size);
                _bw.Write(size);
                _bw.Write((ushort)nameBytes.Length);
                _bw.Write((ushort)0);
                _bw.Write(nameBytes);

                uint crc = 0;
                byte[] buf = new byte[131072];
                int n;
                while ((n = src.Read(buf, 0, buf.Length)) > 0)
                {
                    crc = UpdateCrc(crc, buf, 0, n);
                    _fs.Write(buf, 0, n);
                }

                long endDataPos = _fs.Position;
                _fs.Position = crcAndSizesPos;
                _bw.Write(crc);
                _fs.Position = endDataPos;

                _entries.Add(new ZipEntryMeta
                {
                    NameBytes = nameBytes,
                    Crc32 = crc,
                    Size = size,
                    LocalHeaderOffset = localOff
                });
            }

            public void Finish()
            {
                if (_finished) return;
                _finished = true;
                uint cdOffset = checked((uint)_fs.Position);
                for (int i = 0; i < _entries.Count; i++)
                {
                    var e = _entries[i];
                    _bw.Write(0x02014B50u);
                    _bw.Write((ushort)20);
                    _bw.Write((ushort)20);
                    _bw.Write((ushort)0x0800);
                    _bw.Write((ushort)0); // STORED
                    _bw.Write((ushort)0);
                    _bw.Write((ushort)0);
                    _bw.Write(e.Crc32);
                    _bw.Write(e.Size);
                    _bw.Write(e.Size);
                    _bw.Write((ushort)e.NameBytes.Length);
                    _bw.Write((ushort)0);
                    _bw.Write((ushort)0);
                    _bw.Write((ushort)0);
                    _bw.Write((ushort)0);
                    _bw.Write(0u);
                    _bw.Write(e.LocalHeaderOffset);
                    _bw.Write(e.NameBytes);
                }
                uint cdSize = checked((uint)(_fs.Position - cdOffset));
                ushort count = checked((ushort)_entries.Count);
                _bw.Write(0x06054B50u);
                _bw.Write((ushort)0);
                _bw.Write((ushort)0);
                _bw.Write(count);
                _bw.Write(count);
                _bw.Write(cdSize);
                _bw.Write(cdOffset);
                _bw.Write((ushort)0);
                _bw.Flush();
            }

            public void Dispose()
            {
                Finish();
                _bw.Dispose();
                _fs.Dispose();
            }
        }

        private static Dictionary<string, Dictionary<string, object>> CollectAndroidShaders(
            string byogBaseDir, string workDir, Dictionary<uint, string> commonStrings, out TypeTreeNode shaderNodes)
        {
            shaderNodes = null;
            var shaders = new Dictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);

            string compiledBundlePath = Path.Combine(byogBaseDir, "compiled_android_shaders");
            using (var bnd = new UnityBundleFile(compiledBundlePath, workDir))
            {
                foreach (var entry in bnd.Entries)
                {
                    if (entry.Name.EndsWith(".resS", StringComparison.Ordinal) || entry.Name.EndsWith(".resource", StringComparison.Ordinal))
                        continue;
                    using (var sf = new SerializedFile(bnd.BackingStream, entry.Offset, false, commonStrings))
                    {
                        foreach (var obj in sf.Objects)
                        {
                            if (obj.ClassId == 48)
                            {
                                if (shaderNodes == null && obj.TypeInfo != null && obj.TypeInfo.Node != null)
                                    shaderNodes = obj.TypeInfo.Node;
                                var tree = obj.ReadDict(shaderNodes);
                                string name = GetShaderName(tree);
                                if (!string.IsNullOrEmpty(name) && !shaders.ContainsKey(name))
                                    shaders[name] = tree;
                            }
                        }
                    }
                }
            }

            if (shaderNodes == null) throw new InvalidOperationException("No Shader TypeTree found in compiled_android_shaders");

            string[] extraFiles =
            {
                Path.Combine(byogBaseDir, "Resources", "unity_builtin_extra"),
                Path.Combine(byogBaseDir, "unity default resources")
            };
            foreach (var fp in extraFiles)
            {
                if (!File.Exists(fp)) continue;
                using (var fs = new FileStream(fp, FileMode.Open, FileAccess.Read, FileShare.Read))
                using (var sf = new SerializedFile(fs, 0, true, commonStrings))
                {
                    foreach (var obj in sf.Objects)
                    {
                        if (obj.ClassId != 48) continue;
                        var tree = obj.ReadDict(shaderNodes);
                        string name = GetShaderName(tree);
                        if (!string.IsNullOrEmpty(name) && !shaders.ContainsKey(name))
                            shaders[name] = tree;
                    }
                }
            }
            return shaders;
        }

        private static string GetShaderName(Dictionary<string, object> tree)
        {
            object pfObj;
            if (tree.TryGetValue("m_ParsedForm", out pfObj))
            {
                var pf = pfObj as Dictionary<string, object>;
                object nm;
                if (pf != null && pf.TryGetValue("m_Name", out nm) && nm is string && !string.IsNullOrEmpty((string)nm))
                    return (string)nm;
            }
            object fallback;
            return tree.TryGetValue("m_Name", out fallback) ? (fallback as string ?? "") : "";
        }

        private static string PatchGlobalGameManagers(
            string pcGgmPath, string adGgmPath, string dstGgmPath, SchemaPack schemas, string workDir)
        {
            using (var adFs = new FileStream(adGgmPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var adSf = new SerializedFile(adFs, 0, true, schemas.CommonStrings))
            using (var pcFs = new FileStream(pcGgmPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var pcSf = new SerializedFile(pcFs, 0, true, schemas.CommonStrings))
            {
                string adVer = !string.IsNullOrEmpty(adSf.UnityVersion) ? adSf.UnityVersion : "2020.3.12f1";
                string pcVer = pcSf.UnityVersion;

                var adBsSchema = schemas.GetSchema(141, adVer);
                var pcBsSchema = schemas.GetSchema(141, pcVer);
                var adPsSchema = schemas.GetSchema(129, adVer);
                var pcPsSchema = schemas.GetSchema(129, pcVer);
                var pcGsSchema = schemas.GetSchema(30, pcVer);

                // 1. BuildSettings
                var pcBsObj = FindByClass(pcSf, 141);
                var bsTree = pcBsObj.ReadDict(pcBsSchema);
                bsTree["m_GraphicsAPIs"] = new List<object> { 11, 21 }; // OpenGLES3, Vulkan
                bsTree["m_Version"] = adVer;
                pcBsObj.WriteDict(adBsSchema, bsTree);

                // 2. PlayerSettings (merge PC identifiers into Android template)
                var adPsObj = FindByClass(adSf, 129);
                var pcPsObj = FindByClass(pcSf, 129);
                var mergedPs = adPsObj.ReadDict(adPsSchema);
                var pcPs = pcPsObj.ReadDict(pcPsSchema);

                CopyKeyIfPresent(pcPs, mergedPs, "companyName", "IronhideGameStudio");
                mergedPs["productName"] = "Legends of Kingdom Rush";
                CopyKeyIfPresent(pcPs, mergedPs, "bundleVersion", "3.1.0");
                CopyKeyIfPresent(pcPs, mergedPs, "qualitySettingsNames", null);
                CopyKeyIfPresent(pcPs, mergedPs, "m_StackTraceTypes", null);
                CopyKeyIfPresent(pcPs, mergedPs, "m_ActiveColorSpace", 0);
                mergedPs["m_MTRendering"] = true;
                mergedPs["androidStartInFullscreen"] = true;
                mergedPs["androidRenderOutsideSafeArea"] = true;
                pcPsObj.WriteDict(adPsSchema, mergedPs);

                // 3. GraphicsSettings: Hidden/VideoDecodeOSX (16002) -> VideoDecodeAndroid (16003)
                var pcGsObj = FindByClass(pcSf, 30);
                var gsTree = pcGsObj.ReadDict(pcGsSchema);
                var always = gsTree["m_AlwaysIncludedShaders"] as List<object>;
                if (always != null)
                {
                    bool has16003 = false;
                    for (int i = 0; i < always.Count; i++)
                    {
                        var item = always[i] as Dictionary<string, object>;
                        if (item == null) continue;
                        int fid = Convert.ToInt32(item["m_FileID"]);
                        long pid = Convert.ToInt64(item["m_PathID"]);
                        if (fid == 1 && pid == 16002)
                        {
                            item["m_PathID"] = 16003L;
                            has16003 = true;
                        }
                        else if (fid == 1 && pid == 16003)
                        {
                            has16003 = true;
                        }
                    }
                    if (!has16003)
                    {
                        always.Add(new Dictionary<string, object> { { "m_FileID", 1 }, { "m_PathID", 16003L } });
                    }
                }
                pcGsObj.WriteDict(pcGsSchema, gsTree);

                pcSf.TargetPlatform = BuildTargetAndroid;
                pcSf.UnityVersion = adVer;
                using (var outFs = new FileStream(dstGgmPath, FileMode.Create, FileAccess.Write, FileShare.None))
                    pcSf.Save(outFs, schemas.CommonOffsets, workDir);

                return adVer;
            }
        }

        private static SerializedObject FindByClass(SerializedFile sf, int classId)
        {
            for (int i = 0; i < sf.Objects.Count; i++)
                if (sf.Objects[i].ClassId == classId) return sf.Objects[i];
            throw new InvalidOperationException("ClassId " + classId + " not found");
        }

        private static void CopyKeyIfPresent(Dictionary<string, object> src, Dictionary<string, object> dst, string key, object defaultVal)
        {
            object v;
            if (src.TryGetValue(key, out v)) dst[key] = v;
            else if (defaultVal != null && !dst.ContainsKey(key)) dst[key] = defaultVal;
        }

        private static void PatchScriptingAssemblies(string pcPath, string adPath, string dstPath)
        {
            var pc = ParseStringIntArrays(File.ReadAllText(pcPath, Encoding.UTF8));
            var ad = ParseStringIntArrays(File.ReadAllText(adPath, Encoding.UTF8));

            var names = new List<string>();
            var types = new List<int>();
            var seen = new HashSet<string>(StringComparer.Ordinal);

            for (int i = 0; i < ad.Item1.Count; i++)
                if (ad.Item2[i] == 2 && seen.Add(ad.Item1[i])) { names.Add(ad.Item1[i]); types.Add(ad.Item2[i]); }
            for (int i = 0; i < pc.Item1.Count; i++)
                if (pc.Item2[i] != 2 && seen.Add(pc.Item1[i])) { names.Add(pc.Item1[i]); types.Add(pc.Item2[i]); }
            for (int i = 0; i < ad.Item1.Count; i++)
                if (seen.Add(ad.Item1[i])) { names.Add(ad.Item1[i]); types.Add(ad.Item2[i]); }

            var sb = new StringBuilder("{\"names\":[");
            for (int i = 0; i < names.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append('"').Append(names[i].Replace("\\", "\\\\").Replace("\"", "\\\"")).Append('"');
            }
            sb.Append("],\"types\":[");
            for (int i = 0; i < types.Count; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append(types[i]);
            }
            sb.Append("]}");
            File.WriteAllText(dstPath, sb.ToString(), new UTF8Encoding(false));
        }

        private static Tuple<List<string>, List<int>> ParseStringIntArrays(string json)
        {
            var names = new List<string>();
            var types = new List<int>();
            int ni = json.IndexOf("\"names\"", StringComparison.Ordinal);
            int nStart = json.IndexOf('[', ni) + 1;
            int nEnd = json.IndexOf(']', nStart);
            foreach (var raw in json.Substring(nStart, nEnd - nStart).Split(','))
            {
                string s = raw.Trim();
                if (s.Length >= 2 && s[0] == '"') names.Add(s.Substring(1, s.Length - 2));
            }
            int ti = json.IndexOf("\"types\"", StringComparison.Ordinal);
            int tStart = json.IndexOf('[', ti) + 1;
            int tEnd = json.IndexOf(']', tStart);
            foreach (var raw in json.Substring(tStart, tEnd - tStart).Split(','))
            {
                int val;
                if (int.TryParse(raw.Trim(), out val)) types.Add(val);
            }
            return Tuple.Create(names, types);
        }

        private static void PatchSerializedAssetFile(
            string srcPath, string dstPath, string label, bool patchFlavor,
            string pcDataDir, UnityBundleFile bundleContext, string targetUnityVersion,
            SchemaPack schemas, TypeTreeNode shaderNodes,
            Dictionary<string, Dictionary<string, object>> androidShaders, string workDir)
        {
            using (var fs = new FileStream(srcPath, FileMode.Open, FileAccess.Read, FileShare.Read))
                PatchSerializedStream(fs, 0, true, dstPath, label, patchFlavor, pcDataDir, bundleContext, targetUnityVersion, schemas, shaderNodes, androidShaders, workDir);
        }

        private static void PatchSerializedStream(
            Stream inStream, long baseOffset, bool ownsStream, string dstPath, string label, bool patchFlavor,
            string pcDataDir, UnityBundleFile bundleContext, string targetUnityVersion,
            SchemaPack schemas, TypeTreeNode shaderNodes,
            Dictionary<string, Dictionary<string, object>> androidShaders, string workDir)
        {
            using (var sf = new SerializedFile(inStream, baseOffset, ownsStream, schemas.CommonStrings))
            {
                string pcVer = sf.UnityVersion;
                TypeTreeNode texSchema = null;
                TypeTreeNode txtSchema = null;

                for (int i = 0; i < sf.Objects.Count; i++)
                {
                    var obj = sf.Objects[i];
                    if (obj.ClassId == 48) // Shader
                    {
                        var pcTree = obj.ReadDict(shaderNodes);
                        string name = GetShaderName(pcTree);
                        Dictionary<string, object> adTree;
                        if (!androidShaders.TryGetValue(name, out adTree))
                            throw new InvalidOperationException("Missing compiled Android shader '" + name + "' in " + label);

                        var merged = (Dictionary<string, object>)TypeTreeSerializer.DeepClone(adTree);
                        object deps;
                        if (pcTree.TryGetValue("m_Dependencies", out deps))
                            merged["m_Dependencies"] = TypeTreeSerializer.DeepClone(deps);
                        object nmt;
                        if (pcTree.TryGetValue("m_NonModifiableTextures", out nmt))
                            merged["m_NonModifiableTextures"] = TypeTreeSerializer.DeepClone(nmt);
                        var mPf = (Dictionary<string, object>)merged["m_ParsedForm"];
                        var pcPf = (Dictionary<string, object>)pcTree["m_ParsedForm"];
                        mPf["m_Name"] = pcPf["m_Name"];

                        obj.WriteDict(shaderNodes, merged);
                    }
                    else if (obj.ClassId == 28) // Texture2D
                    {
                        if (texSchema == null)
                            texSchema = obj.TypeInfo != null && obj.TypeInfo.Node != null ? obj.TypeInfo.Node : schemas.GetSchema(28, pcVer);
                        var tree = obj.ReadDict(texSchema);
                        int fmt = Convert.ToInt32(tree["m_TextureFormat"]);
                        if (DxtDecoder.IsDesktopCompressedFormat(fmt))
                        {
                            int w = Convert.ToInt32(tree["m_Width"]);
                            int h = Convert.ToInt32(tree["m_Height"]);
                            byte[] rawImg = tree["image data"] as byte[];
                            if (rawImg == null || rawImg.Length == 0)
                            {
                                var sd = (Dictionary<string, object>)tree["m_StreamData"];
                                long sdOff = Convert.ToInt64(sd["offset"]);
                                uint sdSize = Convert.ToUInt32(sd["size"]);
                                string sdPath = (string)sd["path"];
                                rawImg = ReadStreamDataBytes(sdPath, sdOff, (int)sdSize, pcDataDir, bundleContext);
                                sd["path"] = "";
                                sd["offset"] = 0L;
                                sd["size"] = 0U;
                            }

                            byte[] rgba = DxtDecoder.DecodeToRgba32(rawImg, w, h, fmt);
                            tree["m_TextureFormat"] = 4; // RGBA32
                            tree["m_MipCount"] = 1;
                            tree["m_CompleteImageSize"] = rgba.Length;
                            tree["image data"] = rgba;
                            obj.WriteDict(texSchema, tree);
                        }
                    }
                    else if (patchFlavor && obj.ClassId == 49 && obj.PathId == 1210)
                    {
                        if (txtSchema == null)
                            txtSchema = obj.TypeInfo != null && obj.TypeInfo.Node != null ? obj.TypeInfo.Node : schemas.GetSchema(49, pcVer);
                        var tree = obj.ReadDict(txtSchema);
                        object scriptObj = tree["m_Script"];
                        byte[] sb = scriptObj as byte[];
                        string txt = sb != null ? Encoding.UTF8.GetString(sb) : (scriptObj as string ?? "");
                        if (txt.Contains("\"steam\""))
                        {
                            string patched = txt.Replace("\"store\" : \"steam\"", "\"store\" : \"android\"");
                            tree["m_Script"] = sb != null ? (object)Encoding.UTF8.GetBytes(patched) : patched;
                            obj.WriteDict(txtSchema, tree);
                        }
                    }
                }

                sf.TargetPlatform = BuildTargetAndroid;
                sf.UnityVersion = targetUnityVersion;
                using (var outFs = new FileStream(dstPath, FileMode.Create, FileAccess.Write, FileShare.None))
                    sf.Save(outFs, schemas.CommonOffsets, workDir);
            }
        }

        private static byte[] ReadStreamDataBytes(string sdPath, long offset, int size, string pcDataDir, UnityBundleFile bundleContext)
        {
            string baseName = Path.GetFileName(sdPath.Replace('\\', '/'));
            if (bundleContext != null)
            {
                for (int i = 0; i < bundleContext.Entries.Count; i++)
                {
                    var e = bundleContext.Entries[i];
                    if (string.Equals(Path.GetFileName(e.Name), baseName, StringComparison.OrdinalIgnoreCase))
                    {
                        bundleContext.BackingStream.Position = e.Offset + offset;
                        return new EndianReader(bundleContext.BackingStream, false, true).ReadBytes(size);
                    }
                }
            }
            if (pcDataDir != null)
            {
                string diskPath = Path.Combine(pcDataDir, baseName);
                if (File.Exists(diskPath))
                {
                    using (var fs = new FileStream(diskPath, FileMode.Open, FileAccess.Read, FileShare.Read))
                    {
                        fs.Position = offset;
                        return new EndianReader(fs, false, true).ReadBytes(size);
                    }
                }
            }
            throw new FileNotFoundException("Could not resolve texture m_StreamData: " + sdPath);
        }

        private static void PatchBundle(
            string srcBundlePath, string dstBundlePath, string bundleName, string targetUnityVersion,
            SchemaPack schemas, TypeTreeNode shaderNodes,
            Dictionary<string, Dictionary<string, object>> androidShaders, string workDir)
        {
            if (UnityBundleFile.TryPatchZeroCopyPrefix(srcBundlePath, dstBundlePath, targetUnityVersion, schemas))
                return;

            var tempEntries = new List<string>();
            try
            {
                using (var bnd = new UnityBundleFile(srcBundlePath, workDir))
                {
                    for (int i = 0; i < bnd.Entries.Count; i++)
                    {
                        var e = bnd.Entries[i];
                        if (e.Name.EndsWith(".resS", StringComparison.Ordinal) || e.Name.EndsWith(".resource", StringComparison.Ordinal))
                            continue;
                        string tmpSf = Path.Combine(workDir, "sf_" + bundleName + "_" + i + ".tmp");
                        tempEntries.Add(tmpSf);
                        PatchSerializedStream(
                            bnd.BackingStream, e.Offset, false, tmpSf, "bundle:" + bundleName + "/" + e.Name,
                            false, null, bnd, targetUnityVersion, schemas, shaderNodes, androidShaders, workDir);
                        e.ReplacementPath = tmpSf;
                    }
                    bnd.EngineVersion = targetUnityVersion;
                    using (var outFs = new FileStream(dstBundlePath, FileMode.Create, FileAccess.Write, FileShare.None))
                        bnd.Save(outFs);
                }
            }
            finally
            {
                foreach (var tf in tempEntries)
                    if (File.Exists(tf)) { try { File.Delete(tf); } catch { } }
            }
        }
    }
}
