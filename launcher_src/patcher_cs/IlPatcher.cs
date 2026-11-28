using System;
using System.Collections.Generic;
using System.IO;
using Mono.Cecil;
using Mono.Cecil.Cil;

namespace LOKByog
{
    public static class IlPatcher
    {
        private static readonly string[] KeepAndroidPrefixes = new[]
        {
            "mscorlib.dll",
            "Mono.",
            "netstandard.dll",
            "System.",
            "System.dll",
            "Newtonsoft.Json.dll",
            "UnityEngine.dll"
        };

        public static void PrepareAndPatchManaged(string pcManagedDir, string androidCoreManagedDir, string outManagedDir)
        {
            Directory.CreateDirectory(outManagedDir);

            // 1. Copy clean Android runtime core assemblies
            foreach (var src in Directory.GetFiles(androidCoreManagedDir, "*.dll"))
            {
                File.Copy(src, Path.Combine(outManagedDir, Path.GetFileName(src)), true);
            }

            // 2. Overlay PC game & script assemblies (preserving Android mscorlib/System/Mono/UnityEngine.*Module)
            int copied = 0;
            foreach (var src in Directory.GetFiles(pcManagedDir, "*.dll"))
            {
                string name = Path.GetFileName(src);
                if (name.StartsWith("UnityEngine.", StringComparison.Ordinal) && name.EndsWith("Module.dll", StringComparison.Ordinal))
                    continue;
                bool skip = false;
                for (int i = 0; i < KeepAndroidPrefixes.Length; i++)
                {
                    string p = KeepAndroidPrefixes[i];
                    if (name == p || (p.EndsWith(".", StringComparison.Ordinal) && name.StartsWith(p, StringComparison.Ordinal)))
                    {
                        skip = true;
                        break;
                    }
                }
                if (skip) continue;
                File.Copy(src, Path.Combine(outManagedDir, name), true);
                copied++;
            }

            string targetDll = Path.Combine(outManagedDir, "Ironhide.Legends.dll");
            string tempDll = Path.Combine(outManagedDir, "Ironhide.Legends.patched.dll");
            if (!File.Exists(targetDll))
                throw new FileNotFoundException("Ironhide.Legends.dll not found in PC Managed directory", targetDll);

            var resolver = new DefaultAssemblyResolver();
            resolver.AddSearchDirectory(outManagedDir);
            resolver.AddSearchDirectory(pcManagedDir);
            var rp = new ReaderParameters { AssemblyResolver = resolver, ReadWrite = false };

            using (var asm = AssemblyDefinition.ReadAssembly(targetDll, rp))
            {
                ModuleDefinition mod = asm.MainModule;
                MethodReference getPlatformRef;
                PatchPlatformManager(mod, out getPlatformRef);
                PatchVideoSettings(mod, getPlatformRef);
                PatchMetagamePackedAssets(mod);
                NeutralizeVoidMethod(mod, "Ironhide.Legends.View.Game.Level.QuestSpritesheetLoader", "Awake");
                NeutralizeVoidMethod(mod, "Ironhide.Legends.View.AdventureMetagame.AdventureMetagameManager", "SetupSpritesheets");
                PatchUiAchievements(mod);
                PatchProgressionHelpPopup(mod);
                asm.Write(tempDll);
            }

            File.Delete(targetDll);
            File.Move(tempDll, targetDll);
        }

        private static TypeDefinition FindType(ModuleDefinition mod, string fullName)
        {
            foreach (var t in mod.Types)
                if (t.FullName == fullName) return t;
            return null;
        }

        private static MethodDefinition FindMethod(TypeDefinition type, string name, bool requireBody = true)
        {
            if (type == null) return null;
            foreach (var m in type.Methods)
                if (m.Name == name && (!requireBody || m.HasBody)) return m;
            return null;
        }

        private static void WidenShortBranches(MethodDefinition method)
        {
            var map = new Dictionary<Code, OpCode>
            {
                { Code.Br_S, OpCodes.Br },
                { Code.Brfalse_S, OpCodes.Brfalse },
                { Code.Brtrue_S, OpCodes.Brtrue },
                { Code.Beq_S, OpCodes.Beq },
                { Code.Bge_S, OpCodes.Bge },
                { Code.Bgt_S, OpCodes.Bgt },
                { Code.Ble_S, OpCodes.Ble },
                { Code.Blt_S, OpCodes.Blt },
                { Code.Bne_Un_S, OpCodes.Bne_Un },
                { Code.Bge_Un_S, OpCodes.Bge_Un },
                { Code.Bgt_Un_S, OpCodes.Bgt_Un },
                { Code.Ble_Un_S, OpCodes.Ble_Un },
                { Code.Blt_Un_S, OpCodes.Blt_Un },
                { Code.Leave_S, OpCodes.Leave }
            };
            foreach (var ins in method.Body.Instructions)
            {
                OpCode widened;
                if (map.TryGetValue(ins.OpCode.Code, out widened))
                    ins.OpCode = widened;
            }
        }

        private static void PatchPlatformManager(ModuleDefinition mod, out MethodReference getPlatformRef)
        {
            TypeDefinition pmType = FindType(mod, "Ironhide.Legends.Services.Platform.PlatformManager");
            if (pmType == null) throw new InvalidOperationException("PlatformManager type not found");
            MethodDefinition ctor = null;
            foreach (var m in pmType.Methods)
                if (m.Name == ".ctor" && !m.IsStatic && m.HasBody) { ctor = m; break; }
            if (ctor == null) throw new InvalidOperationException("PlatformManager::.ctor not found");

            WidenShortBranches(ctor);
            var instrs = ctor.Body.Instructions;
            int isEditorIdx = -1;
            for (int i = 0; i < instrs.Count - 1; i++)
            {
                if (instrs[i].OpCode.Code == Code.Call && instrs[i].Operand != null &&
                    instrs[i].Operand.ToString() == "System.Boolean UnityEngine.Application::get_isEditor()")
                {
                    isEditorIdx = i;
                    break;
                }
            }
            if (isEditorIdx < 0) throw new InvalidOperationException("Application::get_isEditor not found in PlatformManager::.ctor");

            Instruction ilIsEditor = instrs[isEditorIdx];
            Instruction drmTarget = (Instruction)instrs[isEditorIdx + 1].Operand;

            getPlatformRef = null;
            FieldReference servicesFld = null;
            FieldReference platformUtilsFld = null;
            MethodReference dictAddRef = null;

            foreach (var ins in instrs)
            {
                if (ins.Operand == null) continue;
                string s = ins.Operand.ToString();
                if (s == "UnityEngine.RuntimePlatform UnityEngine.Application::get_platform()")
                    getPlatformRef = (MethodReference)ins.Operand;
                else if (ins.OpCode.Code == Code.Ldfld && s.Contains("PlatformManager::services"))
                    servicesFld = (FieldReference)ins.Operand;
                else if (ins.OpCode.Code == Code.Stfld && s.Contains("PlatformManager::platformUtils"))
                    platformUtilsFld = (FieldReference)ins.Operand;
                else if (s.Contains("Dictionary") && s.Contains("ServiceType") && s.Contains("IService") && s.Contains("::Add("))
                    dictAddRef = (MethodReference)ins.Operand;
            }

            MethodDefinition dummyUtilsCtor = FindMethod(FindType(mod, "Ironhide.Legends.Services.Platform.DummyPlatformUtils"), ".ctor");
            MethodDefinition dummyAchCtor = FindMethod(FindType(mod, "Ironhide.Legends.Services.Platform.DummyAchievements"), ".ctor");
            MethodDefinition unityCrashCtor = FindMethod(FindType(mod, "Ironhide.Legends.Services.Platform.UnityCrashReport"), ".ctor");

            if (getPlatformRef == null || servicesFld == null || platformUtilsFld == null || dictAddRef == null ||
                dummyUtilsCtor == null || dummyAchCtor == null || unityCrashCtor == null)
                throw new InvalidOperationException("Failed to resolve PlatformManager patch references");

            ILProcessor il = ctor.Body.GetILProcessor();
            Instruction[] added = new[]
            {
                il.Create(OpCodes.Call, getPlatformRef),
                il.Create(OpCodes.Ldc_I4_S, (sbyte)11),
                il.Create(OpCodes.Bne_Un, ilIsEditor),

                il.Create(OpCodes.Ldarg_0),
                il.Create(OpCodes.Newobj, dummyUtilsCtor),
                il.Create(OpCodes.Stfld, platformUtilsFld),

                il.Create(OpCodes.Ldarg_0),
                il.Create(OpCodes.Ldfld, servicesFld),
                il.Create(OpCodes.Ldc_I4_1),
                il.Create(OpCodes.Newobj, dummyAchCtor),
                il.Create(OpCodes.Callvirt, dictAddRef),

                il.Create(OpCodes.Ldarg_0),
                il.Create(OpCodes.Ldfld, servicesFld),
                il.Create(OpCodes.Ldc_I4_4),
                il.Create(OpCodes.Newobj, unityCrashCtor),
                il.Create(OpCodes.Callvirt, dictAddRef),

                il.Create(OpCodes.Br, drmTarget)
            };

            Instruction firstNew = added[0];
            for (int i = 0; i < added.Length; i++) il.InsertBefore(ilIsEditor, added[i]);
            for (int i = 0; i < instrs.Count; i++)
            {
                var ins = instrs[i];
                if (!ReferenceEquals(ins, added[2]) && ReferenceEquals(ins.Operand, ilIsEditor))
                    ins.Operand = firstNew;
            }
        }

        private static void PatchVideoSettings(ModuleDefinition mod, MethodReference getPlatformRef)
        {
            TypeDefinition vidType = null;
            foreach (var t in mod.Types)
                if (t.Name == "UIVideoSettingsDialog") { vidType = t; break; }
            MethodDefinition applyM = FindMethod(vidType, "ApplyCurrentSettings");
            if (applyM == null) return;
            ILProcessor il = applyM.Body.GetILProcessor();
            Instruction first = applyM.Body.Instructions[0];
            il.InsertBefore(first, il.Create(OpCodes.Call, getPlatformRef));
            il.InsertBefore(first, il.Create(OpCodes.Ldc_I4_S, (sbyte)11));
            il.InsertBefore(first, il.Create(OpCodes.Bne_Un_S, first));
            il.InsertBefore(first, il.Create(OpCodes.Ret));
        }

        private static void PatchMetagamePackedAssets(ModuleDefinition mod)
        {
            MethodDefinition sg = FindMethod(FindType(mod, "Ironhide.Legends.Model.Metagame.MetagameManager"), "StartGame");
            if (sg == null) throw new InvalidOperationException("MetagameManager::StartGame not found");
            var instrs = sg.Body.Instructions;
            int stIdx = -1;
            for (int i = 0; i < instrs.Count; i++)
            {
                if (instrs[i].OpCode.Code == Code.Stsfld && instrs[i].Operand != null &&
                    instrs[i].Operand.ToString().Contains("MetaGameScene::usingPackedAssets"))
                {
                    stIdx = i;
                    break;
                }
            }
            if (stIdx < 0) throw new InvalidOperationException("MetaGameScene::usingPackedAssets stsfld not found");

            int checkIdx = -1;
            for (int i = stIdx - 1; i >= 0; i--)
            {
                if (instrs[i].OpCode.Code == Code.Call && instrs[i].Operand != null)
                {
                    string op = instrs[i].Operand.ToString();
                    if (op == "UnityEngine.RuntimePlatform UnityEngine.Application::get_platform()") checkIdx = i;
                    else if (op.Contains("SceneDB::GetScene")) break;
                }
            }
            if (checkIdx < 0) throw new InvalidOperationException("Platform check before usingPackedAssets not found");
            instrs[checkIdx].OpCode = OpCodes.Ldc_I4_0;
            instrs[checkIdx].Operand = null;
            for (int i = checkIdx + 1; i < stIdx; i++)
            {
                instrs[i].OpCode = OpCodes.Nop;
                instrs[i].Operand = null;
            }
        }

        private static void NeutralizeVoidMethod(ModuleDefinition mod, string typeFullName, string methodName)
        {
            MethodDefinition m = FindMethod(FindType(mod, typeFullName), methodName);
            if (m == null) return;
            m.Body.Variables.Clear();
            m.Body.ExceptionHandlers.Clear();
            m.Body.Instructions.Clear();
            m.Body.Instructions.Add(m.Body.GetILProcessor().Create(OpCodes.Ret));
        }

        private static void PatchUiAchievements(ModuleDefinition mod)
        {
            MethodDefinition m = FindMethod(FindType(mod, "Ironhide.Legends.View.Metagame.Screens.Achievements.UIAchievements"), "Start");
            if (m == null) return;
            var ai = m.Body.Instructions;
            if (ai.Count >= 8 && ai[0].OpCode.Code == Code.Call && ai[4].OpCode.Code == Code.Callvirt)
            {
                ILProcessor il = m.Body.GetILProcessor();
                Instruction origLdarg0 = ai[1];
                Instruction invokeLdarg0 = ai[5];
                il.InsertAfter(ai[0], il.Create(OpCodes.Br_S, invokeLdarg0));
                il.InsertAfter(ai[0], il.Create(OpCodes.Pop));
                il.InsertAfter(ai[0], il.Create(OpCodes.Brtrue_S, origLdarg0));
                il.InsertAfter(ai[0], il.Create(OpCodes.Dup));
            }
        }

        private static void PatchProgressionHelpPopup(ModuleDefinition mod)
        {
            MethodDefinition m = FindMethod(FindType(mod, "Ironhide.Legends.View.Metagame.Screens.ProgressionHelp.UIProgressionHelpPopup"), "Next");
            if (m == null) return;
            foreach (var ins in m.Body.Instructions)
            {
                if (ins.OpCode.Code == Code.Bne_Un_S)
                {
                    ins.OpCode = OpCodes.Blt_S;
                    break;
                }
            }
        }
    }
}
