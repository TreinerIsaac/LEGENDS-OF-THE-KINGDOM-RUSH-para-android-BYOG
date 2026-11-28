using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace LOKByog
{
    public sealed class EndianReader : IDisposable
    {
        public Stream BaseStream { get; private set; }
        public bool BigEndian { get; set; }
        public readonly long BaseOffset;
        private readonly bool _leaveOpen;
        private readonly byte[] _buf = new byte[8];

        public EndianReader(Stream stream, bool bigEndian = false, bool leaveOpen = false, long baseOffset = 0)
        {
            BaseStream = stream;
            BigEndian = bigEndian;
            _leaveOpen = leaveOpen;
            BaseOffset = baseOffset;
        }

        public EndianReader(byte[] data, bool bigEndian = false)
            : this(new MemoryStream(data, false), bigEndian, false, 0)
        {
        }

        public long Position
        {
            get { return BaseStream.Position; }
            set { BaseStream.Position = value; }
        }

        public long Length { get { return BaseStream.Length; } }

        public void Align(int alignment = 4)
        {
            long mod = (Position - BaseOffset) % alignment;
            if (mod != 0) Position += alignment - mod;
        }

        public byte[] ReadBytes(int count)
        {
            if (count == 0) return new byte[0];
            byte[] res = new byte[count];
            int total = 0;
            while (total < count)
            {
                int n = BaseStream.Read(res, total, count - total);
                if (n <= 0) throw new EndOfStreamException();
                total += n;
            }
            return res;
        }

        private void ReadExact(int count)
        {
            int total = 0;
            while (total < count)
            {
                int n = BaseStream.Read(_buf, total, count - total);
                if (n <= 0) throw new EndOfStreamException();
                total += n;
            }
            if (BigEndian && count > 1) Array.Reverse(_buf, 0, count);
        }

        public byte ReadUInt8()
        {
            int b = BaseStream.ReadByte();
            if (b < 0) throw new EndOfStreamException();
            return (byte)b;
        }

        public sbyte ReadSInt8() { return (sbyte)ReadUInt8(); }
        public bool ReadBool() { return ReadUInt8() != 0; }
        public short ReadInt16() { ReadExact(2); return BitConverter.ToInt16(_buf, 0); }
        public ushort ReadUInt16() { ReadExact(2); return BitConverter.ToUInt16(_buf, 0); }
        public int ReadInt32() { ReadExact(4); return BitConverter.ToInt32(_buf, 0); }
        public uint ReadUInt32() { ReadExact(4); return BitConverter.ToUInt32(_buf, 0); }
        public long ReadInt64() { ReadExact(8); return BitConverter.ToInt64(_buf, 0); }
        public ulong ReadUInt64() { ReadExact(8); return BitConverter.ToUInt64(_buf, 0); }
        public float ReadFloat() { ReadExact(4); return BitConverter.ToSingle(_buf, 0); }
        public double ReadDouble() { ReadExact(8); return BitConverter.ToDouble(_buf, 0); }

        public string ReadCString()
        {
            var ms = new MemoryStream();
            int b;
            while ((b = BaseStream.ReadByte()) > 0)
                ms.WriteByte((byte)b);
            if (b < 0) throw new EndOfStreamException();
            return Encoding.UTF8.GetString(ms.ToArray());
        }

        public string ReadAlignedString()
        {
            int len = ReadInt32();
            if (len < 0 || len > 64 * 1024 * 1024) throw new InvalidDataException("Bad string len " + len);
            byte[] bytes = ReadBytes(len);
            Align(4);
            return Encoding.UTF8.GetString(bytes);
        }

        public int[] ReadInt32Array()
        {
            int count = ReadInt32();
            int[] arr = new int[count];
            for (int i = 0; i < count; i++) arr[i] = ReadInt32();
            return arr;
        }

        public void Dispose()
        {
            if (!_leaveOpen) BaseStream.Dispose();
        }
    }

    public sealed class EndianWriter : IDisposable
    {
        public Stream BaseStream { get; private set; }
        public bool BigEndian { get; set; }
        private readonly bool _leaveOpen;
        private readonly byte[] _buf = new byte[8];

        public EndianWriter(Stream stream, bool bigEndian = false, bool leaveOpen = false)
        {
            BaseStream = stream;
            BigEndian = bigEndian;
            _leaveOpen = leaveOpen;
        }

        public EndianWriter(bool bigEndian = false)
            : this(new MemoryStream(), bigEndian, false)
        {
        }

        public long Position
        {
            get { return BaseStream.Position; }
            set { BaseStream.Position = value; }
        }

        public long Length { get { return BaseStream.Length; } }

        public byte[] ToArray()
        {
            var ms = BaseStream as MemoryStream;
            if (ms != null) return ms.ToArray();
            throw new InvalidOperationException("Not backed by MemoryStream");
        }

        public void Align(int alignment = 4)
        {
            long mod = Position % alignment;
            if (mod != 0)
            {
                int pad = (int)(alignment - mod);
                for (int i = 0; i < pad; i++) BaseStream.WriteByte(0);
            }
        }

        public void WriteBytes(byte[] bytes)
        {
            if (bytes != null && bytes.Length > 0)
                BaseStream.Write(bytes, 0, bytes.Length);
        }

        private void WriteRaw(byte[] raw)
        {
            if (BigEndian && raw.Length > 1)
            {
                byte[] copy = new byte[raw.Length];
                Buffer.BlockCopy(raw, 0, copy, 0, raw.Length);
                Array.Reverse(copy);
                BaseStream.Write(copy, 0, copy.Length);
            }
            else
            {
                BaseStream.Write(raw, 0, raw.Length);
            }
        }

        public void WriteUInt8(byte v) { BaseStream.WriteByte(v); }
        public void WriteSInt8(sbyte v) { BaseStream.WriteByte((byte)v); }
        public void WriteBool(bool v) { BaseStream.WriteByte(v ? (byte)1 : (byte)0); }
        public void WriteInt16(short v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteUInt16(ushort v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteInt32(int v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteUInt32(uint v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteInt64(long v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteUInt64(ulong v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteFloat(float v) { WriteRaw(BitConverter.GetBytes(v)); }
        public void WriteDouble(double v) { WriteRaw(BitConverter.GetBytes(v)); }

        public void WriteCString(string s)
        {
            if (!string.IsNullOrEmpty(s))
            {
                byte[] b = Encoding.UTF8.GetBytes(s);
                BaseStream.Write(b, 0, b.Length);
            }
            BaseStream.WriteByte(0);
        }

        public void WriteAlignedString(string s)
        {
            byte[] b = string.IsNullOrEmpty(s) ? new byte[0] : Encoding.UTF8.GetBytes(s);
            WriteInt32(b.Length);
            WriteBytes(b);
            Align(4);
        }

        public void WriteInt32Array(int[] arr)
        {
            WriteInt32(arr.Length);
            for (int i = 0; i < arr.Length; i++) WriteInt32(arr[i]);
        }

        public void Dispose()
        {
            if (!_leaveOpen) BaseStream.Dispose();
        }
    }

    public sealed class TypeTreeNode
    {
        public short Version;
        public byte Level;
        public byte TypeFlags;
        public string TypeName;
        public string Name;
        public int ByteSize;
        public int Index;
        public int MetaFlag;
        public ulong RefTypeHash;
        public List<TypeTreeNode> Children = new List<TypeTreeNode>();

        public bool IsAligned { get { return (MetaFlag & 0x4000) != 0; } }

        public static TypeTreeNode BuildTree(List<TypeTreeNode> flat)
        {
            var root = new TypeTreeNode { Level = 255 };
            var stack = new Stack<TypeTreeNode>();
            stack.Push(root);
            TypeTreeNode prev = root;
            TypeTreeNode parent = root;

            foreach (var node in flat)
            {
                node.Children.Clear();
                if (prev != root)
                {
                    if (node.Level > prev.Level)
                    {
                        stack.Push(parent);
                        parent = prev;
                    }
                    else if (node.Level < prev.Level)
                    {
                        while (stack.Count > 1 && node.Level <= parent.Level)
                            parent = stack.Pop();
                    }
                }
                parent.Children.Add(node);
                prev = node;
            }
            return root.Children[0];
        }

        public static TypeTreeNode ParseBlob(EndianReader r, int fileVersion, Dictionary<uint, string> commonStrings)
        {
            if (fileVersion >= 23)
            {
                uint magic = r.ReadUInt32();
                int fmtVer = r.ReadInt32();
            }
            int nodeCount = r.ReadInt32();
            int strBufLen = r.ReadInt32();
            int stride = (fileVersion >= 19) ? 32 : 24;
            byte[] nodeData = r.ReadBytes(nodeCount * stride);
            byte[] strData = r.ReadBytes(strBufLen);

            var list = new List<TypeTreeNode>(nodeCount);
            using (var nr = new EndianReader(nodeData, r.BigEndian))
            using (var sr = new EndianReader(strData, false))
            {
                for (int i = 0; i < nodeCount; i++)
                {
                    short ver = nr.ReadInt16();
                    byte lvl = nr.ReadUInt8();
                    byte tflags = nr.ReadUInt8();
                    uint typeOff = nr.ReadUInt32();
                    uint nameOff = nr.ReadUInt32();
                    int byteSize = nr.ReadInt32();
                    int index = nr.ReadInt32();
                    int meta = nr.ReadInt32();
                    ulong refHash = (fileVersion >= 19) ? nr.ReadUInt64() : 0;

                    list.Add(new TypeTreeNode
                    {
                        Version = ver,
                        Level = lvl,
                        TypeFlags = tflags,
                        TypeName = ReadStr(sr, typeOff, commonStrings),
                        Name = ReadStr(sr, nameOff, commonStrings),
                        ByteSize = byteSize,
                        Index = index,
                        MetaFlag = meta,
                        RefTypeHash = refHash
                    });
                }
            }
            return BuildTree(list);
        }

        private static string ReadStr(EndianReader sr, uint val, Dictionary<uint, string> commonStrings)
        {
            if ((val & 0x80000000u) == 0)
            {
                sr.Position = val;
                return sr.ReadCString();
            }
            uint off = val & 0x7FFFFFFFu;
            string s;
            return commonStrings.TryGetValue(off, out s) ? s : off.ToString();
        }

        public void DumpBlob(EndianWriter w, int fileVersion, Dictionary<string, uint> commonOffsetMap)
        {
            var flat = new List<TypeTreeNode>();
            Flatten(this, flat);

            using (var nw = new EndianWriter(w.BigEndian))
            using (var sw = new EndianWriter(false))
            {
                var strCache = new Dictionary<string, uint>(StringComparer.Ordinal);
                Func<string, uint> writeStr = s =>
                {
                    uint off;
                    if (strCache.TryGetValue(s, out off)) return off;
                    uint coff;
                    if (commonOffsetMap != null && commonOffsetMap.TryGetValue(s, out coff))
                    {
                        off = coff | 0x80000000u;
                    }
                    else
                    {
                        off = (uint)sw.Position;
                        sw.WriteCString(s);
                    }
                    strCache[s] = off;
                    return off;
                };

                foreach (var n in flat)
                {
                    nw.WriteInt16(n.Version);
                    nw.WriteUInt8(n.Level);
                    nw.WriteUInt8(n.TypeFlags);
                    nw.WriteUInt32(writeStr(n.TypeName));
                    nw.WriteUInt32(writeStr(n.Name));
                    nw.WriteInt32(n.ByteSize);
                    nw.WriteInt32(n.Index);
                    nw.WriteInt32(n.MetaFlag);
                    if (fileVersion >= 19) nw.WriteUInt64(n.RefTypeHash);
                }

                byte[] sb = sw.ToArray();
                byte[] nb = nw.ToArray();
                w.WriteInt32(flat.Count);
                w.WriteInt32(sb.Length);
                w.WriteBytes(nb);
                w.WriteBytes(sb);
            }
        }

        private static void Flatten(TypeTreeNode n, List<TypeTreeNode> outList)
        {
            outList.Add(n);
            for (int i = 0; i < n.Children.Count; i++) Flatten(n.Children[i], outList);
        }
    }

    public sealed class SchemaPack
    {
        public readonly Dictionary<uint, string> CommonStrings = new Dictionary<uint, string>();
        public readonly Dictionary<string, uint> CommonOffsets = new Dictionary<string, uint>(StringComparer.Ordinal);
        private readonly Dictionary<int, TypeTreeNode> _schemas = new Dictionary<int, TypeTreeNode>();
        private readonly Dictionary<string, int> _verMap = new Dictionary<string, int>(StringComparer.Ordinal);

        public static SchemaPack Load(string path)
        {
            var pack = new SchemaPack();
            using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var r = new EndianReader(fs, false))
            {
                byte[] magic = r.ReadBytes(4);
                if (Encoding.ASCII.GetString(magic) != "BYS1")
                    throw new InvalidDataException("Invalid schema pack magic");

                ushort commonCount = r.ReadUInt16();
                for (int i = 0; i < commonCount; i++)
                {
                    uint off = r.ReadUInt32();
                    string s = ReadLenStr(r);
                    pack.CommonStrings[off] = s;
                    if (!pack.CommonOffsets.ContainsKey(s)) pack.CommonOffsets[s] = off;
                }

                ushort schemaCount = r.ReadUInt16();
                for (int i = 0; i < schemaCount; i++)
                {
                    int sid = r.ReadInt32();
                    int cid = r.ReadInt32();
                    ushort nCount = r.ReadUInt16();
                    var flat = new List<TypeTreeNode>(nCount);
                    for (int k = 0; k < nCount; k++)
                    {
                        short ver = r.ReadInt16();
                        byte lvl = r.ReadUInt8();
                        byte tf = r.ReadUInt8();
                        string tn = ReadLenStr(r);
                        string nm = ReadLenStr(r);
                        int bs = r.ReadInt32();
                        int idx = r.ReadInt32();
                        int meta = r.ReadInt32();
                        ulong rh = r.ReadUInt64();
                        flat.Add(new TypeTreeNode
                        {
                            Version = ver, Level = lvl, TypeFlags = tf, TypeName = tn, Name = nm,
                            ByteSize = bs, Index = idx, MetaFlag = meta, RefTypeHash = rh
                        });
                    }
                    pack._schemas[sid] = TypeTreeNode.BuildTree(flat);
                }

                uint vmCount = r.ReadUInt32();
                for (uint i = 0; i < vmCount; i++)
                {
                    string ver = ReadLenStr(r);
                    int cid = r.ReadInt32();
                    ushort sid = r.ReadUInt16();
                    pack._verMap[ver + "|" + cid] = sid;
                }
            }
            return pack;
        }

        private static string ReadLenStr(EndianReader r)
        {
            ushort len = r.ReadUInt16();
            return Encoding.UTF8.GetString(r.ReadBytes(len));
        }

        public TypeTreeNode GetSchema(int classId, string unityVersion)
        {
            int sid;
            if (!string.IsNullOrEmpty(unityVersion) && _verMap.TryGetValue(unityVersion + "|" + classId, out sid))
                return _schemas[sid];
            if (_verMap.TryGetValue("2020.3.18f1|" + classId, out sid))
                return _schemas[sid];
            if (_verMap.TryGetValue("2020.3.12f1|" + classId, out sid))
                return _schemas[sid];
            throw new KeyNotFoundException("Missing schema for classId " + classId + " version " + unityVersion);
        }
    }

    public static class TypeTreeSerializer
    {
        public static object ReadValue(TypeTreeNode node, EndianReader r)
        {
            bool align = node.IsAligned;
            object val;
            string t = node.TypeName;

            if (t == "SInt8") val = r.ReadSInt8();
            else if (t == "UInt8" || t == "char") val = r.ReadUInt8();
            else if (t == "short" || t == "SInt16") val = r.ReadInt16();
            else if (t == "unsigned short" || t == "UInt16") val = r.ReadUInt16();
            else if (t == "int" || t == "SInt32") val = r.ReadInt32();
            else if (t == "unsigned int" || t == "UInt32" || t == "Type*") val = r.ReadUInt32();
            else if (t == "long long" || t == "SInt64") val = r.ReadInt64();
            else if (t == "unsigned long long" || t == "UInt64" || t == "FileSize") val = r.ReadUInt64();
            else if (t == "float") val = r.ReadFloat();
            else if (t == "double") val = r.ReadDouble();
            else if (t == "bool") val = r.ReadBool();
            else if (t == "string") { val = r.ReadAlignedString(); }
            else if (t == "TypelessData")
            {
                int count = r.ReadInt32();
                val = r.ReadBytes(count);
            }
            else if (t == "pair")
            {
                object k = ReadValue(node.Children[0], r);
                object v = ReadValue(node.Children[1], r);
                val = new KeyValuePair<object, object>(k, v);
            }
            else if (node.Children.Count > 0 && node.Children[0].TypeName == "Array")
            {
                var arrNode = node.Children[0];
                if (arrNode.IsAligned) align = true;
                int count = r.ReadInt32();
                var sub = arrNode.Children[1];
                if (sub.TypeName == "UInt8" || sub.TypeName == "SInt8")
                {
                    val = r.ReadBytes(count);
                    if (sub.IsAligned) r.Align(4);
                }
                else
                {
                    var list = new List<object>(count);
                    for (int i = 0; i < count; i++) list.Add(ReadValue(sub, r));
                    val = list;
                }
            }
            else
            {
                var dict = new Dictionary<string, object>(StringComparer.Ordinal);
                for (int i = 0; i < node.Children.Count; i++)
                {
                    var ch = node.Children[i];
                    dict[ch.Name] = ReadValue(ch, r);
                }
                val = dict;
            }

            if (align) r.Align(4);
            return val;
        }

        public static void WriteValue(TypeTreeNode node, object val, EndianWriter w)
        {
            bool align = node.IsAligned;
            string t = node.TypeName;

            if (t == "SInt8") w.WriteSInt8(Convert.ToSByte(val));
            else if (t == "UInt8" || t == "char") w.WriteUInt8(Convert.ToByte(val));
            else if (t == "short" || t == "SInt16") w.WriteInt16(Convert.ToInt16(val));
            else if (t == "unsigned short" || t == "UInt16") w.WriteUInt16(Convert.ToUInt16(val));
            else if (t == "int" || t == "SInt32") w.WriteInt32(Convert.ToInt32(val));
            else if (t == "unsigned int" || t == "UInt32" || t == "Type*") w.WriteUInt32(Convert.ToUInt32(val));
            else if (t == "long long" || t == "SInt64") w.WriteInt64(Convert.ToInt64(val));
            else if (t == "unsigned long long" || t == "UInt64" || t == "FileSize") w.WriteUInt64(Convert.ToUInt64(val));
            else if (t == "float") w.WriteFloat(Convert.ToSingle(val));
            else if (t == "double") w.WriteDouble(Convert.ToDouble(val));
            else if (t == "bool") w.WriteBool(Convert.ToBoolean(val));
            else if (t == "string") w.WriteAlignedString((string)val ?? "");
            else if (t == "TypelessData")
            {
                byte[] bytes = (byte[])val ?? new byte[0];
                w.WriteInt32(bytes.Length);
                w.WriteBytes(bytes);
            }
            else if (t == "pair")
            {
                var kv = (KeyValuePair<object, object>)val;
                WriteValue(node.Children[0], kv.Key, w);
                WriteValue(node.Children[1], kv.Value, w);
            }
            else if (node.Children.Count > 0 && node.Children[0].TypeName == "Array")
            {
                var arrNode = node.Children[0];
                if (arrNode.IsAligned) align = true;
                var sub = arrNode.Children[1];
                byte[] rawBytes = val as byte[];
                if (rawBytes != null)
                {
                    w.WriteInt32(rawBytes.Length);
                    w.WriteBytes(rawBytes);
                    if (sub.IsAligned) w.Align(4);
                }
                else
                {
                    var list = (System.Collections.IList)val;
                    w.WriteInt32(list.Count);
                    for (int i = 0; i < list.Count; i++) WriteValue(sub, list[i], w);
                }
            }
            else
            {
                var dict = (Dictionary<string, object>)val;
                for (int i = 0; i < node.Children.Count; i++)
                {
                    var ch = node.Children[i];
                    WriteValue(ch, dict[ch.Name], w);
                }
            }

            if (align) w.Align(4);
        }

        public static object DeepClone(object obj)
        {
            var d = obj as Dictionary<string, object>;
            if (d != null)
            {
                var copy = new Dictionary<string, object>(d.Count, StringComparer.Ordinal);
                foreach (var kv in d) copy[kv.Key] = DeepClone(kv.Value);
                return copy;
            }
            var l = obj as List<object>;
            if (l != null)
            {
                var copy = new List<object>(l.Count);
                for (int i = 0; i < l.Count; i++) copy.Add(DeepClone(l[i]));
                return copy;
            }
            var b = obj as byte[];
            if (b != null)
            {
                var copy = new byte[b.Length];
                Buffer.BlockCopy(b, 0, copy, 0, b.Length);
                return copy;
            }
            if (obj is KeyValuePair<object, object>)
            {
                var kv = (KeyValuePair<object, object>)obj;
                return new KeyValuePair<object, object>(DeepClone(kv.Key), DeepClone(kv.Value));
            }
            return obj;
        }
    }

    public sealed class SerializedType
    {
        public int ClassId;
        public bool IsStrippedType;
        public short ScriptTypeIndex = -1;
        public byte[] ScriptId;
        public byte[] OldTypeHash;
        public TypeTreeNode Node;
        public string RefClassName;
        public string RefNamespace;
        public string RefAssemblyName;
        public int[] TypeDependencies;
    }

    public sealed class SerializedObject
    {
        public long PathId;
        public long ByteStart;
        public uint ByteSize;
        public int TypeId;
        public int ClassId;
        public SerializedType TypeInfo;
        public byte[] ModifiedData;

        internal SerializedFile Owner;

        public byte[] GetBytes()
        {
            if (ModifiedData != null) return ModifiedData;
            return Owner.ReadObjectSlice(ByteStart, (int)ByteSize);
        }

        public Dictionary<string, object> ReadDict(TypeTreeNode schema)
        {
            using (var r = new EndianReader(GetBytes(), Owner.BigEndian))
                return (Dictionary<string, object>)TypeTreeSerializer.ReadValue(schema, r);
        }

        public void WriteDict(TypeTreeNode schema, Dictionary<string, object> dict)
        {
            using (var w = new EndianWriter(Owner.BigEndian))
            {
                TypeTreeSerializer.WriteValue(schema, dict, w);
                ModifiedData = w.ToArray();
            }
        }
    }

    public sealed class FileIdentifier
    {
        public string TempEmpty;
        public byte[] Guid;
        public int Type;
        public string Path;
    }

    public sealed class LocalObjectId
    {
        public int FileIndex;
        public long LocalId;
    }

    public sealed class SerializedFile : IDisposable
    {
        public uint Version;
        public bool BigEndian;
        public byte[] Reserved;
        public long DataOffset;
        public long Unknown;
        public string UnityVersion;
        public int TargetPlatform;
        public bool EnableTypeTree;
        public uint BigIdEnabled;
        public List<SerializedType> Types = new List<SerializedType>();
        public List<SerializedObject> Objects = new List<SerializedObject>();
        public List<LocalObjectId> ScriptTypes = new List<LocalObjectId>();
        public List<FileIdentifier> Externals = new List<FileIdentifier>();
        public List<SerializedType> RefTypes = new List<SerializedType>();
        public string UserInformation = "";

        private Stream _backingStream;
        private long _baseOffset;
        private bool _ownsStream;
        private Dictionary<uint, string> _commonStrings;

        public SerializedFile(Stream stream, long offset, bool ownsStream, Dictionary<uint, string> commonStrings)
        {
            _backingStream = stream;
            _baseOffset = offset;
            _ownsStream = ownsStream;
            _commonStrings = commonStrings ?? new Dictionary<uint, string>();
            Parse();
        }

        public byte[] ReadObjectSlice(long absByteStart, int size)
        {
            _backingStream.Position = _baseOffset + absByteStart;
            var r = new EndianReader(_backingStream, BigEndian, true);
            return r.ReadBytes(size);
        }

        public void CopyObjectSlice(long absByteStart, int size, Stream dst)
        {
            _backingStream.Position = _baseOffset + absByteStart;
            byte[] buf = new byte[Math.Min(size, 65536)];
            int rem = size;
            while (rem > 0)
            {
                int n = _backingStream.Read(buf, 0, Math.Min(rem, buf.Length));
                if (n <= 0) throw new EndOfStreamException();
                dst.Write(buf, 0, n);
                rem -= n;
            }
        }

        private void Parse()
        {
            _backingStream.Position = _baseOffset;
            var r = new EndianReader(_backingStream, true, true, _baseOffset);
            uint metaSize = r.ReadUInt32();
            long fileSize = r.ReadUInt32();
            Version = r.ReadUInt32();
            DataOffset = r.ReadUInt32();

            if (Version >= 9)
            {
                BigEndian = r.ReadBool();
                Reserved = r.ReadBytes(3);
                if (Version >= 22)
                {
                    metaSize = r.ReadUInt32();
                    fileSize = r.ReadInt64();
                    DataOffset = r.ReadInt64();
                    Unknown = r.ReadInt64();
                }
            }

            r.BigEndian = BigEndian;
            UnityVersion = Version >= 7 ? r.ReadCString() : "";
            TargetPlatform = Version >= 8 ? r.ReadInt32() : 0;
            EnableTypeTree = Version >= 13 && r.ReadBool();

            int typeCount = r.ReadInt32();
            for (int i = 0; i < typeCount; i++) Types.Add(ReadType(r, false));

            if (Version >= 7 && Version < 14) BigIdEnabled = r.ReadUInt32();

            int objCount = r.ReadInt32();
            for (int i = 0; i < objCount; i++)
            {
                if (BigIdEnabled == 0 && Version >= 14) r.Align(4);
                long pathId = (Version < 14 && BigIdEnabled == 0) ? r.ReadInt32() : r.ReadInt64();
                long bStart = (Version >= 22) ? r.ReadInt64() : r.ReadUInt32();
                uint bSize = r.ReadUInt32();
                int typeId = r.ReadInt32();
                int classId = typeId;
                SerializedType st = null;
                if (Version < 16)
                {
                    classId = r.ReadUInt16();
                    foreach (var t in Types) if (t.ClassId == typeId) { st = t; break; }
                }
                else
                {
                    st = Types[typeId];
                    classId = st.ClassId;
                }
                Objects.Add(new SerializedObject
                {
                    PathId = pathId,
                    ByteStart = DataOffset + bStart,
                    ByteSize = bSize,
                    TypeId = typeId,
                    ClassId = classId,
                    TypeInfo = st,
                    Owner = this
                });
            }

            if (Version >= 11)
            {
                int sc = r.ReadInt32();
                for (int i = 0; i < sc; i++)
                {
                    int fi = r.ReadInt32();
                    if (Version >= 14) r.Align(4);
                    long li = Version < 14 ? r.ReadInt32() : r.ReadInt64();
                    ScriptTypes.Add(new LocalObjectId { FileIndex = fi, LocalId = li });
                }
            }

            int extCount = r.ReadInt32();
            for (int i = 0; i < extCount; i++)
            {
                string te = Version >= 6 ? r.ReadCString() : "";
                byte[] guid = Version >= 5 ? r.ReadBytes(16) : null;
                int et = Version >= 5 ? r.ReadInt32() : 0;
                string ep = r.ReadCString();
                Externals.Add(new FileIdentifier { TempEmpty = te, Guid = guid, Type = et, Path = ep });
            }

            if (Version >= 20)
            {
                int rtCount = r.ReadInt32();
                for (int i = 0; i < rtCount; i++) RefTypes.Add(ReadType(r, true));
            }

            if (Version >= 5) UserInformation = r.ReadCString();
        }

        private SerializedType ReadType(EndianReader r, bool isRef)
        {
            var st = new SerializedType();
            st.ClassId = r.ReadInt32();
            if (Version >= 16) st.IsStrippedType = r.ReadBool();
            if (Version >= 17) st.ScriptTypeIndex = r.ReadInt16();
            if (Version >= 13)
            {
                if ((isRef && st.ScriptTypeIndex >= 0) || (Version < 16 && st.ClassId < 0) || (Version >= 16 && st.ClassId == 114))
                    st.ScriptId = r.ReadBytes(16);
                st.OldTypeHash = r.ReadBytes(16);
            }
            if (EnableTypeTree)
            {
                st.Node = TypeTreeNode.ParseBlob(r, (int)Version, _commonStrings);
                if (Version >= 21)
                {
                    if (isRef)
                    {
                        st.RefClassName = r.ReadCString();
                        st.RefNamespace = r.ReadCString();
                        st.RefAssemblyName = r.ReadCString();
                    }
                    else
                    {
                        st.TypeDependencies = r.ReadInt32Array();
                    }
                }
            }
            return st;
        }

        private void WriteType(SerializedType st, EndianWriter w, bool isRef, Dictionary<string, uint> commonOffsets)
        {
            w.WriteInt32(st.ClassId);
            if (Version >= 16) w.WriteBool(st.IsStrippedType);
            if (Version >= 17) w.WriteInt16(st.ScriptTypeIndex);
            if (Version >= 13)
            {
                if ((isRef && st.ScriptTypeIndex >= 0) || (Version < 16 && st.ClassId < 0) || (Version >= 16 && st.ClassId == 114))
                    w.WriteBytes(st.ScriptId);
                w.WriteBytes(st.OldTypeHash);
            }
            if (EnableTypeTree)
            {
                st.Node.DumpBlob(w, (int)Version, commonOffsets);
                if (Version >= 21)
                {
                    if (isRef)
                    {
                        w.WriteCString(st.RefClassName);
                        w.WriteCString(st.RefNamespace);
                        w.WriteCString(st.RefAssemblyName);
                    }
                    else
                    {
                        w.WriteInt32Array(st.TypeDependencies ?? new int[0]);
                    }
                }
            }
        }

        public void Save(Stream outStream, Dictionary<string, uint> commonOffsets, string tempWorkDir = null)
        {
            string tmpDataPath = tempWorkDir != null ? Path.Combine(tempWorkDir, "sf_" + Guid.NewGuid().ToString("N") + ".tmp") : null;
            Stream dataStream = tmpDataPath != null
                ? (Stream)new FileStream(tmpDataPath, FileMode.Create, FileAccess.ReadWrite, FileShare.None)
                : new MemoryStream();

            try
            {
                using (var metaW = new EndianWriter(BigEndian))
                using (var dataW = new EndianWriter(dataStream, BigEndian, true))
                {
                    if (Version >= 7) metaW.WriteCString(UnityVersion);
                    if (Version >= 8) metaW.WriteInt32(TargetPlatform);
                    if (Version >= 13) metaW.WriteBool(EnableTypeTree);

                    metaW.WriteInt32(Types.Count);
                    for (int i = 0; i < Types.Count; i++) WriteType(Types[i], metaW, false, commonOffsets);

                    if (Version >= 7 && Version < 14) metaW.WriteUInt32(BigIdEnabled);

                    var sortedObjs = new List<SerializedObject>(Objects);
                    sortedObjs.Sort((a, b) => a.PathId.CompareTo(b.PathId));

                    metaW.WriteInt32(sortedObjs.Count);
                    for (int i = 0; i < sortedObjs.Count; i++)
                    {
                        var o = sortedObjs[i];
                        if (BigIdEnabled == 0 && Version >= 14) metaW.Align(4);
                        metaW.WriteInt64(o.PathId);
                        metaW.WriteInt64(dataW.Position);
                        if (o.ModifiedData != null)
                        {
                            metaW.WriteUInt32((uint)o.ModifiedData.Length);
                            dataW.WriteBytes(o.ModifiedData);
                        }
                        else
                        {
                            metaW.WriteUInt32(o.ByteSize);
                            CopyObjectSlice(o.ByteStart, (int)o.ByteSize, dataStream);
                        }
                        dataW.Align(8);
                        metaW.WriteInt32(o.TypeId);
                    }

                    if (Version >= 11)
                    {
                        metaW.WriteInt32(ScriptTypes.Count);
                        for (int i = 0; i < ScriptTypes.Count; i++)
                        {
                            metaW.WriteInt32(ScriptTypes[i].FileIndex);
                            if (Version >= 14) metaW.Align(4);
                            metaW.WriteInt64(ScriptTypes[i].LocalId);
                        }
                    }

                    metaW.WriteInt32(Externals.Count);
                    for (int i = 0; i < Externals.Count; i++)
                    {
                        var e = Externals[i];
                        if (Version >= 6) metaW.WriteCString(e.TempEmpty ?? "");
                        if (Version >= 5)
                        {
                            metaW.WriteBytes(e.Guid);
                            metaW.WriteInt32(e.Type);
                        }
                        metaW.WriteCString(e.Path);
                    }

                    if (Version >= 20)
                    {
                        metaW.WriteInt32(RefTypes.Count);
                        for (int i = 0; i < RefTypes.Count; i++) WriteType(RefTypes[i], metaW, true, commonOffsets);
                    }

                    if (Version >= 5) metaW.WriteCString(UserInformation ?? "");

                    byte[] metaBytes = metaW.ToArray();
                    long headerSize = Version >= 22 ? 48 : 20;
                    long dataOff = headerSize + metaBytes.Length;
                    long pad = (16 - (dataOff % 16)) % 16;
                    dataOff += pad;
                    long fileSize = dataOff + dataStream.Length;

                    using (var hw = new EndianWriter(outStream, true, true))
                    {
                        if (Version >= 22)
                        {
                            hw.WriteUInt32(0);
                            hw.WriteUInt32(0);
                            hw.WriteUInt32(Version);
                            hw.WriteUInt32(0);
                            hw.WriteBool(BigEndian);
                            hw.WriteBytes(Reserved ?? new byte[3]);
                            hw.WriteUInt32((uint)metaBytes.Length);
                            hw.WriteInt64(fileSize);
                            hw.WriteInt64(dataOff);
                            hw.WriteInt64(Unknown);
                        }
                        else
                        {
                            hw.WriteUInt32((uint)metaBytes.Length);
                            hw.WriteUInt32((uint)fileSize);
                            hw.WriteUInt32(Version);
                            hw.WriteUInt32((uint)dataOff);
                            hw.WriteBool(BigEndian);
                            hw.WriteBytes(Reserved ?? new byte[3]);
                        }
                        hw.WriteBytes(metaBytes);
                        for (long p = 0; p < pad; p++) outStream.WriteByte(0);
                    }
                }

                dataStream.Position = 0;
                dataStream.CopyTo(outStream);
            }
            finally
            {
                dataStream.Dispose();
                if (tmpDataPath != null && File.Exists(tmpDataPath)) File.Delete(tmpDataPath);
            }
        }

        public void Dispose()
        {
            if (_ownsStream && _backingStream != null) _backingStream.Dispose();
        }
    }

    public sealed class BundleEntry
    {
        public string Name;
        public long Offset;
        public long Size;
        public uint Flags;
        public string ReplacementPath;
    }

    public sealed class UnityBundleFile : IDisposable
    {
        public string Signature;
        public uint FormatVersion;
        public string PlayerVersion;
        public string EngineVersion;
        public uint DataFlags;
        public readonly List<BundleEntry> Entries = new List<BundleEntry>();
        public string BackingDataFile { get; private set; }
        public Stream BackingStream { get; private set; }
        private readonly string _workDir;

        public UnityBundleFile(string bundlePath, string workDir)
        {
            _workDir = workDir;
            Read(bundlePath);
        }

        private void Read(string path)
        {
            using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var r = new EndianReader(fs, true, true))
            {
                Signature = r.ReadCString();
                if (Signature != "UnityFS") throw new NotSupportedException("Unsupported bundle signature: " + Signature);
                FormatVersion = r.ReadUInt32();
                PlayerVersion = r.ReadCString();
                EngineVersion = r.ReadCString();
                r.ReadInt64(); // totalSize
                uint compSize = r.ReadUInt32();
                uint uncompSize = r.ReadUInt32();
                DataFlags = r.ReadUInt32();

                if (FormatVersion >= 7) r.Align(16);

                long blocksStartPos = r.Position;
                byte[] compBlocksInfo;
                if ((DataFlags & 0x80u) != 0)
                {
                    r.Position = r.Length - compSize;
                    compBlocksInfo = r.ReadBytes((int)compSize);
                    r.Position = blocksStartPos;
                }
                else
                {
                    compBlocksInfo = r.ReadBytes((int)compSize);
                }

                uint infoComp = DataFlags & 0x3Fu;
                byte[] blocksInfoBytes = infoComp == 0 ? compBlocksInfo : DecompressBlock(infoComp, compBlocksInfo, (int)uncompSize);

                int blockCount;
                var blocks = new List<Tuple<uint, uint, ushort>>();
                using (var br = new EndianReader(blocksInfoBytes, true))
                {
                    br.ReadBytes(16); // hash
                    blockCount = br.ReadInt32();
                    for (int i = 0; i < blockCount; i++)
                    {
                        uint u = br.ReadUInt32();
                        uint c = br.ReadUInt32();
                        ushort fl = br.ReadUInt16();
                        blocks.Add(Tuple.Create(u, c, fl));
                    }
                    int nodeCount = br.ReadInt32();
                    for (int i = 0; i < nodeCount; i++)
                    {
                        long off = br.ReadInt64();
                        long sz = br.ReadInt64();
                        uint fl = br.ReadUInt32();
                        string nm = br.ReadCString();
                        Entries.Add(new BundleEntry { Offset = off, Size = sz, Flags = fl, Name = nm });
                    }
                }

                BackingDataFile = Path.Combine(_workDir, "bnd_" + Guid.NewGuid().ToString("N") + ".raw");
                using (var outRaw = new FileStream(BackingDataFile, FileMode.Create, FileAccess.Write, FileShare.None))
                {
                    for (int i = 0; i < blocks.Count; i++)
                    {
                        var blk = blocks[i];
                        byte[] cData = r.ReadBytes((int)blk.Item2);
                        uint bComp = (uint)(blk.Item3 & 0x3F);
                        byte[] uData = bComp == 0 ? cData : DecompressBlock(bComp, cData, (int)blk.Item1);
                        outRaw.Write(uData, 0, uData.Length);
                    }
                }
                BackingStream = new FileStream(BackingDataFile, FileMode.Open, FileAccess.Read, FileShare.Read);
            }
        }

        private static byte[] DecompressBlock(uint compType, byte[] data, int uncompSize)
        {
            if (compType == 2 || compType == 3)
                return Lz4Codec.Decompress(data, uncompSize);
            throw new NotSupportedException("Unsupported UnityFS block compression type: " + compType);
        }

        public void Save(Stream outStream)
        {
            const int ChunkSize = 0x20000;
            uint dataFlags = 0x42; // Combined DirectoryInfo + LZ4

            string tmpBlocksPath = Path.Combine(_workDir, "bnd_comp_" + Guid.NewGuid().ToString("N") + ".tmp");
            var blockInfos = new List<Tuple<uint, uint, ushort>>();
            var dirList = new List<Tuple<string, uint, long, long>>();

            try
            {
                using (var compOut = new FileStream(tmpBlocksPath, FileMode.Create, FileAccess.ReadWrite, FileShare.None))
                {
                    byte[] chunkBuf = new byte[ChunkSize];
                    int filled = 0;
                    long curOffset = 0;

                    Action flushChunk = () =>
                    {
                        if (filled == 0) return;
                        byte[] comp = Lz4Codec.Compress(chunkBuf, 0, filled);
                        if (comp != null && comp.Length < filled)
                        {
                            compOut.Write(comp, 0, comp.Length);
                            blockInfos.Add(Tuple.Create((uint)filled, (uint)comp.Length, (ushort)0x02));
                        }
                        else
                        {
                            compOut.Write(chunkBuf, 0, filled);
                            blockInfos.Add(Tuple.Create((uint)filled, (uint)filled, (ushort)0x00));
                        }
                        filled = 0;
                    };

                    Action<Stream, long> appendStream = (src, len) =>
                    {
                        long rem = len;
                        while (rem > 0)
                        {
                            int toRead = (int)Math.Min(rem, ChunkSize - filled);
                            int n = src.Read(chunkBuf, filled, toRead);
                            if (n <= 0) throw new EndOfStreamException();
                            filled += n;
                            rem -= n;
                            if (filled == ChunkSize) flushChunk();
                        }
                    };

                    for (int i = 0; i < Entries.Count; i++)
                    {
                        var e = Entries[i];
                        if (e.ReplacementPath != null)
                        {
                            long fLen = new FileInfo(e.ReplacementPath).Length;
                            dirList.Add(Tuple.Create(e.Name, e.Flags, curOffset, fLen));
                            curOffset += fLen;
                            using (var fs = new FileStream(e.ReplacementPath, FileMode.Open, FileAccess.Read, FileShare.Read))
                                appendStream(fs, fLen);
                        }
                        else
                        {
                            dirList.Add(Tuple.Create(e.Name, e.Flags, curOffset, e.Size));
                            curOffset += e.Size;
                            BackingStream.Position = e.Offset;
                            appendStream(BackingStream, e.Size);
                        }
                    }
                    flushChunk();

                    byte[] blockInfoRaw;
                    using (var bw = new EndianWriter(true))
                    {
                        bw.WriteBytes(new byte[16]);
                        bw.WriteInt32(blockInfos.Count);
                        for (int i = 0; i < blockInfos.Count; i++)
                        {
                            bw.WriteUInt32(blockInfos[i].Item1);
                            bw.WriteUInt32(blockInfos[i].Item2);
                            bw.WriteUInt16(blockInfos[i].Item3);
                        }
                        bw.WriteInt32(dirList.Count);
                        for (int i = 0; i < dirList.Count; i++)
                        {
                            bw.WriteInt64(dirList[i].Item3);
                            bw.WriteInt64(dirList[i].Item4);
                            bw.WriteUInt32(dirList[i].Item2);
                            bw.WriteCString(dirList[i].Item1);
                        }
                        blockInfoRaw = bw.ToArray();
                    }

                    byte[] blockInfoComp = Lz4Codec.Compress(blockInfoRaw, 0, blockInfoRaw.Length);
                    if (blockInfoComp == null || blockInfoComp.Length >= blockInfoRaw.Length)
                    {
                        blockInfoComp = blockInfoRaw;
                        dataFlags = 0x40;
                    }

                    long startPos = outStream.Position;
                    long totalSizePos;
                    using (var hw = new EndianWriter(outStream, true, true))
                    {
                        hw.WriteCString("UnityFS");
                        hw.WriteUInt32(FormatVersion);
                        hw.WriteCString(PlayerVersion);
                        hw.WriteCString(EngineVersion);
                        totalSizePos = outStream.Position;
                        hw.WriteInt64(0);
                        hw.WriteUInt32((uint)blockInfoComp.Length);
                        hw.WriteUInt32((uint)blockInfoRaw.Length);
                        hw.WriteUInt32(dataFlags);
                        if (FormatVersion >= 7) hw.Align(16);
                        hw.WriteBytes(blockInfoComp);
                    }

                    compOut.Position = 0;
                    compOut.CopyTo(outStream);

                    long endPos = outStream.Position;
                    outStream.Position = startPos + (totalSizePos - startPos);
                    using (var pw = new EndianWriter(outStream, true, true))
                        pw.WriteInt64(endPos - startPos);
                    outStream.Position = endPos;
                }
            }
            finally
            {
                if (File.Exists(tmpBlocksPath)) File.Delete(tmpBlocksPath);
            }
        }

        public static bool TryPatchZeroCopyPrefix(
            string srcPath, string dstPath, string targetUnityVersion, SchemaPack schemas)
        {
            using (var fs = new FileStream(srcPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var r = new EndianReader(fs, true, true))
            {
                string sig = r.ReadCString();
                if (sig != "UnityFS") return false;
                uint fmtVer = r.ReadUInt32();
                string playerVer = r.ReadCString();
                string engineVer = r.ReadCString();
                if (fmtVer < 7 || engineVer.Length != targetUnityVersion.Length) return false;

                r.ReadInt64(); // totalSize
                uint compInfoSz = r.ReadUInt32();
                uint uncompInfoSz = r.ReadUInt32();
                uint dataFlags = r.ReadUInt32();
                if ((dataFlags & 0x80u) != 0) return false;
                r.Align(16);

                byte[] compBlocksInfo = r.ReadBytes((int)compInfoSz);
                uint infoComp = dataFlags & 0x3Fu;
                byte[] blocksInfoBytes = infoComp == 0 ? compBlocksInfo : DecompressBlock(infoComp, compBlocksInfo, (int)uncompInfoSz);

                var blocks = new List<Tuple<uint, uint, ushort>>();
                var entries = new List<BundleEntry>();
                byte[] uncompHash;
                using (var br = new EndianReader(blocksInfoBytes, true))
                {
                    uncompHash = br.ReadBytes(16);
                    int blockCount = br.ReadInt32();
                    for (int i = 0; i < blockCount; i++)
                    {
                        uint u = br.ReadUInt32();
                        uint c = br.ReadUInt32();
                        ushort fl = br.ReadUInt16();
                        blocks.Add(Tuple.Create(u, c, fl));
                    }
                    int nodeCount = br.ReadInt32();
                    for (int i = 0; i < nodeCount; i++)
                    {
                        long off = br.ReadInt64();
                        long sz = br.ReadInt64();
                        uint fl = br.ReadUInt32();
                        string nm = br.ReadCString();
                        entries.Add(new BundleEntry { Offset = off, Size = sz, Flags = fl, Name = nm });
                    }
                }

                if (entries.Count < 2 || blocks.Count == 0) return false;
                if (entries[0].Offset != 0 || entries[0].Size <= 0 || entries[0].Size > 16 * 1024 * 1024) return false;
                if (entries[0].Name.EndsWith(".resS", StringComparison.Ordinal) || entries[0].Name.EndsWith(".resource", StringComparison.Ordinal))
                    return false;
                for (int i = 1; i < entries.Count; i++)
                {
                    if (!entries[i].Name.EndsWith(".resS", StringComparison.Ordinal) &&
                        !entries[i].Name.EndsWith(".resource", StringComparison.Ordinal))
                        return false;
                }

                // Decompress only the leading blocks needed to cover Entries[0]
                long prefixUncomp = 0;
                long prefixComp = 0;
                int splitCount = 0;
                for (int i = 0; i < blocks.Count; i++)
                {
                    prefixUncomp += blocks[i].Item1;
                    prefixComp += blocks[i].Item2;
                    splitCount = i + 1;
                    if (prefixUncomp >= entries[0].Size) break;
                }
                if (prefixUncomp < entries[0].Size || prefixUncomp > 32 * 1024 * 1024) return false;

                long blocksDataStart = fs.Position;
                byte[] prefixBuf = new byte[prefixUncomp];
                int writeOff = 0;
                for (int i = 0; i < splitCount; i++)
                {
                    var blk = blocks[i];
                    byte[] cData = r.ReadBytes((int)blk.Item2);
                    uint bComp = (uint)(blk.Item3 & 0x3F);
                    if (bComp == 0)
                    {
                        Buffer.BlockCopy(cData, 0, prefixBuf, writeOff, (int)blk.Item1);
                    }
                    else
                    {
                        byte[] uData = DecompressBlock(bComp, cData, (int)blk.Item1);
                        Buffer.BlockCopy(uData, 0, prefixBuf, writeOff, uData.Length);
                    }
                    writeOff += (int)blk.Item1;
                }

                // Inspect CAB-0 in RAM: must have 0 Shaders, 0 DXT textures, v22+, and matching version length
                using (var ms = new MemoryStream(prefixBuf, 0, (int)entries[0].Size, false))
                using (var sf = new SerializedFile(ms, 0, true, schemas.CommonStrings))
                {
                    if (sf.Version < 22 || sf.BigEndian || sf.UnityVersion.Length != targetUnityVersion.Length)
                        return false;

                    // Verify exact header offsets 48 (UnityVersion) and 48 + len + 1 (TargetPlatform)
                    int verOff = 48;
                    int platOff = verOff + targetUnityVersion.Length + 1;
                    if (platOff + 4 > (int)entries[0].Size) return false;
                    if (Encoding.UTF8.GetString(prefixBuf, verOff, sf.UnityVersion.Length) != sf.UnityVersion) return false;
                    if (prefixBuf[verOff + sf.UnityVersion.Length] != 0) return false;
                    if (BitConverter.ToInt32(prefixBuf, platOff) != sf.TargetPlatform) return false;

                    TypeTreeNode texSchema = null;
                    for (int i = 0; i < sf.Objects.Count; i++)
                    {
                        var obj = sf.Objects[i];
                        if (obj.ClassId == 48) return false;
                        if (obj.ClassId == 28)
                        {
                            if (texSchema == null)
                                texSchema = obj.TypeInfo != null && obj.TypeInfo.Node != null ? obj.TypeInfo.Node : schemas.GetSchema(28, sf.UnityVersion);
                            var tree = obj.ReadDict(texSchema);
                            int tf = Convert.ToInt32(tree["m_TextureFormat"]);
                            if (DxtDecoder.IsDesktopCompressedFormat(tf)) return false;
                        }
                    }

                    // Patch UnityVersion & TargetPlatform=13 cleanly in-place
                    byte[] verBytes = Encoding.UTF8.GetBytes(targetUnityVersion);
                    Buffer.BlockCopy(verBytes, 0, prefixBuf, verOff, verBytes.Length);
                    prefixBuf[platOff] = 13;
                    prefixBuf[platOff + 1] = 0;
                    prefixBuf[platOff + 2] = 0;
                    prefixBuf[platOff + 3] = 0;
                }

                // Recompress only blocks[0..splitCount-1] at original block sizes
                var newPrefixCompChunks = new List<byte[]>(splitCount);
                var newBlocks = new List<Tuple<uint, uint, ushort>>(blocks.Count);
                int srcOff = 0;
                for (int i = 0; i < splitCount; i++)
                {
                    int uSz = (int)blocks[i].Item1;
                    byte[] comp = Lz4Codec.Compress(prefixBuf, srcOff, uSz);
                    if (comp != null && comp.Length < uSz)
                    {
                        newPrefixCompChunks.Add(comp);
                        newBlocks.Add(Tuple.Create((uint)uSz, (uint)comp.Length, (ushort)0x02));
                    }
                    else
                    {
                        byte[] raw = new byte[uSz];
                        Buffer.BlockCopy(prefixBuf, srcOff, raw, 0, uSz);
                        newPrefixCompChunks.Add(raw);
                        newBlocks.Add(Tuple.Create((uint)uSz, (uint)uSz, (ushort)0x00));
                    }
                    srcOff += uSz;
                }
                for (int i = splitCount; i < blocks.Count; i++)
                    newBlocks.Add(blocks[i]);

                byte[] newBlocksInfoRaw;
                using (var bw = new EndianWriter(true))
                {
                    bw.WriteBytes(uncompHash);
                    bw.WriteInt32(newBlocks.Count);
                    for (int i = 0; i < newBlocks.Count; i++)
                    {
                        bw.WriteUInt32(newBlocks[i].Item1);
                        bw.WriteUInt32(newBlocks[i].Item2);
                        bw.WriteUInt16(newBlocks[i].Item3);
                    }
                    bw.WriteInt32(entries.Count);
                    for (int i = 0; i < entries.Count; i++)
                    {
                        bw.WriteInt64(entries[i].Offset);
                        bw.WriteInt64(entries[i].Size);
                        bw.WriteUInt32(entries[i].Flags);
                        bw.WriteCString(entries[i].Name);
                    }
                    newBlocksInfoRaw = bw.ToArray();
                }

                uint outFlags = 0x42;
                byte[] newBlocksInfoComp = Lz4Codec.Compress(newBlocksInfoRaw, 0, newBlocksInfoRaw.Length);
                if (newBlocksInfoComp == null || newBlocksInfoComp.Length >= newBlocksInfoRaw.Length)
                {
                    newBlocksInfoComp = newBlocksInfoRaw;
                    outFlags = 0x40;
                }

                long srcRestStart = blocksDataStart + prefixComp;
                fs.Position = srcRestStart;

                using (var outFs = new FileStream(dstPath, FileMode.Create, FileAccess.Write, FileShare.None))
                {
                    long totalSizePos;
                    using (var hw = new EndianWriter(outFs, true, true))
                    {
                        hw.WriteCString("UnityFS");
                        hw.WriteUInt32(fmtVer);
                        hw.WriteCString(playerVer);
                        hw.WriteCString(targetUnityVersion);
                        totalSizePos = outFs.Position;
                        hw.WriteInt64(0);
                        hw.WriteUInt32((uint)newBlocksInfoComp.Length);
                        hw.WriteUInt32((uint)newBlocksInfoRaw.Length);
                        hw.WriteUInt32(outFlags);
                        hw.Align(16);
                        hw.WriteBytes(newBlocksInfoComp);
                    }

                    for (int i = 0; i < newPrefixCompChunks.Count; i++)
                        outFs.Write(newPrefixCompChunks[i], 0, newPrefixCompChunks[i].Length);

                    byte[] copyBuf = new byte[262144];
                    int nr;
                    while ((nr = fs.Read(copyBuf, 0, copyBuf.Length)) > 0)
                        outFs.Write(copyBuf, 0, nr);

                    long endPos = outFs.Position;
                    outFs.Position = totalSizePos;
                    using (var pw = new EndianWriter(outFs, true, true))
                        pw.WriteInt64(endPos);
                }

                return true;
            }
        }

        public void Dispose()
        {
            if (BackingStream != null) BackingStream.Dispose();
            if (BackingDataFile != null && File.Exists(BackingDataFile)) File.Delete(BackingDataFile);
        }
    }
}
