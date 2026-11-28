param(
    [Parameter(Mandatory=$true)][string]$PcManaged,
    [string]$AndroidManaged = "",
    [string]$CecilPath = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $AndroidManaged) {
    $AndroidManaged = Join-Path $repoRoot "AndroidProject\unityLibrary\src\main\assets\bin\Data\Managed"
}
if (-not (Test-Path $PcManaged)) {
    throw "PC Managed folder not found: $PcManaged"
}
if (-not (Test-Path $AndroidManaged)) {
    throw "Android Managed folder not found: $AndroidManaged"
}
if (-not $CecilPath) {
    $cecilCandidate = Get-ChildItem "C:\Program Files\Unity\Hub\Editor\2020.3.*\Editor\Data\Managed\Unity.Cecil.dll" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($cecilCandidate) {
        $CecilPath = $cecilCandidate.FullName
    }
}
if (-not $CecilPath -or -not (Test-Path $CecilPath)) {
    throw "Unity.Cecil.dll not found. Pass -CecilPath explicitly."
}

# Copy non-core/game DLLs from PC to Android Managed folder.
# Keep 2020.3.12f1 AndroidPlayer mscorlib, System*, Mono*, netstandard, UnityEngine.dll, and UnityEngine.*Module.dll,
# EXCEPT copy PC's UnityEngine.UI.dll, Unity.TextMeshPro.dll, and Unity.Timeline.dll so script TypeHashes match game assets.
$keepAndroidPrefixes = @(
    "mscorlib.dll",
    "Mono.",
    "netstandard.dll",
    "System.",
    "System.dll",
    "Newtonsoft.Json.dll",
    "UnityEngine.dll"
)

$pcDlls = Get-ChildItem "$PcManaged\*.dll"
$copied = 0
foreach ($dll in $pcDlls) {
    $name = $dll.Name
    if ($name -like "UnityEngine.*Module.dll") { continue }
    $skip = $false
    foreach ($p in $keepAndroidPrefixes) {
        if ($name -eq $p -or ($p.EndsWith(".") -and $name.StartsWith($p))) {
            $skip = $true
            break
        }
    }
    if ($skip) { continue }
    Copy-Item -Force $dll.FullName (Join-Path $AndroidManaged $name)
    $copied++
}
Write-Host "Copied $copied game/third-party DLLs to $AndroidManaged"

# Load Mono.Cecil and patch Ironhide.Legends.dll
Add-Type -Path $CecilPath
$rocksPath = [System.IO.Path]::Combine([System.IO.Path]::GetDirectoryName($CecilPath), "Unity.Cecil.Rocks.dll")
if (Test-Path $rocksPath) { Add-Type -Path $rocksPath }

$targetDll = Join-Path $AndroidManaged "Ironhide.Legends.dll"
$tempDll = Join-Path $AndroidManaged "Ironhide.Legends.patched.dll"

$resolver = New-Object Mono.Cecil.DefaultAssemblyResolver
$resolver.AddSearchDirectory($AndroidManaged)
$resolver.AddSearchDirectory($PcManaged)

$rp = New-Object Mono.Cecil.ReaderParameters
$rp.AssemblyResolver = $resolver
$rp.ReadWrite = $false

$asm = [Mono.Cecil.AssemblyDefinition]::ReadAssembly($targetDll, $rp)
$mod = $asm.MainModule

$pmType = $mod.Types | Where-Object { $_.FullName -eq "Ironhide.Legends.Services.Platform.PlatformManager" }
if (-not $pmType) { throw "PlatformManager type not found" }
$ctor = $pmType.Methods | Where-Object { $_.Name -eq ".ctor" -and -not $_.IsStatic }
if (-not $ctor) { throw "PlatformManager::.ctor not found" }

# Helper to widen short branches to avoid 1-byte offset overflow
$shortToLong = @{
    [Mono.Cecil.Cil.OpCodes]::Br_S       = [Mono.Cecil.Cil.OpCodes]::Br
    [Mono.Cecil.Cil.OpCodes]::Brfalse_S  = [Mono.Cecil.Cil.OpCodes]::Brfalse
    [Mono.Cecil.Cil.OpCodes]::Brtrue_S   = [Mono.Cecil.Cil.OpCodes]::Brtrue
    [Mono.Cecil.Cil.OpCodes]::Beq_S      = [Mono.Cecil.Cil.OpCodes]::Beq
    [Mono.Cecil.Cil.OpCodes]::Bge_S      = [Mono.Cecil.Cil.OpCodes]::Bge
    [Mono.Cecil.Cil.OpCodes]::Bgt_S      = [Mono.Cecil.Cil.OpCodes]::Bgt
    [Mono.Cecil.Cil.OpCodes]::Ble_S      = [Mono.Cecil.Cil.OpCodes]::Ble
    [Mono.Cecil.Cil.OpCodes]::Blt_S      = [Mono.Cecil.Cil.OpCodes]::Blt
    [Mono.Cecil.Cil.OpCodes]::Bne_Un_S   = [Mono.Cecil.Cil.OpCodes]::Bne_Un
    [Mono.Cecil.Cil.OpCodes]::Bge_Un_S   = [Mono.Cecil.Cil.OpCodes]::Bge_Un
    [Mono.Cecil.Cil.OpCodes]::Bgt_Un_S   = [Mono.Cecil.Cil.OpCodes]::Bgt_Un
    [Mono.Cecil.Cil.OpCodes]::Ble_Un_S   = [Mono.Cecil.Cil.OpCodes]::Ble_Un
    [Mono.Cecil.Cil.OpCodes]::Blt_Un_S   = [Mono.Cecil.Cil.OpCodes]::Blt_Un
    [Mono.Cecil.Cil.OpCodes]::Leave_S    = [Mono.Cecil.Cil.OpCodes]::Leave
}

foreach ($ins in $ctor.Body.Instructions) {
    if ($shortToLong.ContainsKey($ins.OpCode)) {
        $ins.OpCode = $shortToLong[$ins.OpCode]
    }
}

# Locate 'call bool UnityEngine.Application::get_isEditor()' followed by 'brfalse <drmTarget>'
$instrs = $ctor.Body.Instructions
$isEditorIdx = -1
for ($i = 0; $i -lt $instrs.Count - 1; $i++) {
    if ($instrs[$i].OpCode -eq [Mono.Cecil.Cil.OpCodes]::Call -and
        $instrs[$i].Operand.ToString() -eq "System.Boolean UnityEngine.Application::get_isEditor()") {
        $isEditorIdx = $i
        break
    }
}
if ($isEditorIdx -lt 0) { throw "Could not find Application::get_isEditor call in PlatformManager::.ctor" }

$ilIsEditor = $instrs[$isEditorIdx]
$ilBrFalse = $instrs[$isEditorIdx + 1]
$drmTarget = [Mono.Cecil.Cil.Instruction]$ilBrFalse.Operand

# Resolve needed member references already present in Ironhide.Legends.dll
$getPlatformRef = $null
$servicesFldRef = $null
$platformUtilsFldRef = $null
$dictAddRef = $null
foreach ($ins in $instrs) {
    if ($ins.Operand -ne $null) {
        $opStr = $ins.Operand.ToString()
        if ($opStr -eq 'UnityEngine.RuntimePlatform UnityEngine.Application::get_platform()') { $getPlatformRef = $ins.Operand }
        elseif ($opStr -like '*PlatformManager::services' -and $ins.OpCode -eq [Mono.Cecil.Cil.OpCodes]::Ldfld) { $servicesFldRef = $ins.Operand }
        elseif ($opStr -like '*PlatformManager::platformUtils' -and $ins.OpCode -eq [Mono.Cecil.Cil.OpCodes]::Stfld) { $platformUtilsFldRef = $ins.Operand }
        elseif ($opStr -match 'Dictionary.*ServiceType.*IService.*::Add') { $dictAddRef = $ins.Operand }
    }
}

$dummyUtilsCtor = ($mod.Types | Where-Object { $_.FullName -eq 'Ironhide.Legends.Services.Platform.DummyPlatformUtils' }).Methods | Where-Object { $_.Name -eq '.ctor' -and -not $_.IsStatic } | Select-Object -First 1
$dummyAchCtor = ($mod.Types | Where-Object { $_.FullName -eq 'Ironhide.Legends.Services.Platform.DummyAchievements' }).Methods | Where-Object { $_.Name -eq '.ctor' -and -not $_.IsStatic } | Select-Object -First 1
$unityCrashCtor = ($mod.Types | Where-Object { $_.FullName -eq 'Ironhide.Legends.Services.Platform.UnityCrashReport' }).Methods | Where-Object { $_.Name -eq '.ctor' -and -not $_.IsStatic } | Select-Object -First 1

if (-not ($getPlatformRef -and $servicesFldRef -and $platformUtilsFldRef -and $dictAddRef -and $dummyUtilsCtor -and $dummyAchCtor -and $unityCrashCtor)) {
    throw "Failed to resolve: gp=$($getPlatformRef -ne $null) sf=$($servicesFldRef -ne $null) pu=$($platformUtilsFldRef -ne $null) da=$($dictAddRef -ne $null) du=$($dummyUtilsCtor -ne $null) dc=$($dummyAchCtor -ne $null) uc=$($unityCrashCtor -ne $null)"
}

$il = $ctor.Body.GetILProcessor()

# Build:
#   if (Application.platform == RuntimePlatform.Android (11)) {
#       this.platformUtils = new DummyPlatformUtils();
#       this.services.Add(ServiceType.Achievements (1), new DummyAchievements());
#       this.services.Add(ServiceType.CrashReport (4), new UnityCrashReport());
#       goto drmTarget;
#   }
$newInstrs = @(
    $il.Create([Mono.Cecil.Cil.OpCodes]::Call, $getPlatformRef),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldc_I4_S, [sbyte]11),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Bne_Un, $ilIsEditor),

    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Newobj, $dummyUtilsCtor),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Stfld, $platformUtilsFldRef),

    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldfld, $servicesFldRef),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldc_I4_1),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Newobj, $dummyAchCtor),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Callvirt, $dictAddRef),

    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldarg_0),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldfld, $servicesFldRef),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Ldc_I4_4),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Newobj, $unityCrashCtor),
    $il.Create([Mono.Cecil.Cil.OpCodes]::Callvirt, $dictAddRef),

    $il.Create([Mono.Cecil.Cil.OpCodes]::Br, $drmTarget)
)

$firstNew = $newInstrs[0]
foreach ($ni in $newInstrs) {
    $il.InsertBefore($ilIsEditor, $ni)
}

# Retarget any existing branch originally pointing to ilIsEditor so it runs the Android check first
foreach ($ins in $ctor.Body.Instructions) {
    if ($ins -ne $newInstrs[2] -and $ins.Operand -is [Mono.Cecil.Cil.Instruction] -and [object]::ReferenceEquals($ins.Operand, $ilIsEditor)) {
        $ins.Operand = $firstNew
    }
}

# Also prevent UIVideoSettingsDialog::ApplyCurrentSettings from calling Screen.SetResolution on Android
$vidType = $mod.Types | Where-Object { $_.Name -eq "UIVideoSettingsDialog" }
if ($vidType) {
    $applyM = $vidType.Methods | Where-Object { $_.Name -eq "ApplyCurrentSettings" -and $_.HasBody }
    if ($applyM) {
        $vil = $applyM.Body.GetILProcessor()
        $vFirst = $applyM.Body.Instructions[0]
        $vRet = $vil.Create([Mono.Cecil.Cil.OpCodes]::Ret)
        $vil.InsertBefore($vFirst, $vil.Create([Mono.Cecil.Cil.OpCodes]::Call, $getPlatformRef))
        $vil.InsertBefore($vFirst, $vil.Create([Mono.Cecil.Cil.OpCodes]::Ldc_I4_S, [sbyte]11))
        $vil.InsertBefore($vFirst, $vil.Create([Mono.Cecil.Cil.OpCodes]::Bne_Un_S, $vFirst))
        $vil.InsertBefore($vFirst, $vRet)
        Write-Host "Patched UIVideoSettingsDialog::ApplyCurrentSettings to skip Screen.SetResolution on Android"
    }
}

# Force MetaGameScene::usingPackedAssets = false in MetagameManager::StartGame so PC spritesheets bundle loads properly
$mmType = $mod.Types | Where-Object { $_.FullName -eq "Ironhide.Legends.Model.Metagame.MetagameManager" }
$sgM = $mmType.Methods | Where-Object { $_.Name -eq "StartGame" -and $_.HasBody }
if (-not $sgM) { throw "MetagameManager::StartGame not found" }
$sgInstrs = $sgM.Body.Instructions
$stPackedIdx = -1
for ($i = 0; $i -lt $sgInstrs.Count; $i++) {
    if ($sgInstrs[$i].OpCode -eq [Mono.Cecil.Cil.OpCodes]::Stsfld -and
        $sgInstrs[$i].Operand.ToString() -like "*MetaGameScene::usingPackedAssets*") {
        $stPackedIdx = $i
        break
    }
}
if ($stPackedIdx -lt 0) { throw "usingPackedAssets stsfld not found in MetagameManager::StartGame" }
# Walk back to the platform check start (call Application::get_platform) right before stsfld
$platCheckIdx = -1
for ($i = $stPackedIdx - 1; $i -ge 0; $i--) {
    if ($sgInstrs[$i].OpCode -eq [Mono.Cecil.Cil.OpCodes]::Call -and
        $sgInstrs[$i].Operand.ToString() -eq "UnityEngine.RuntimePlatform UnityEngine.Application::get_platform()") {
        $platCheckIdx = $i
    } elseif ($sgInstrs[$i].OpCode -eq [Mono.Cecil.Cil.OpCodes]::Call -and
              $sgInstrs[$i].Operand.ToString() -like "*SceneDB::GetScene*") {
        break
    }
}
if ($platCheckIdx -lt 0) { throw "Could not find platform check before usingPackedAssets" }
# Replace first instruction at $platCheckIdx in-place with ldc.i4.0 and nop the rest until $stPackedIdx
# so all branch targets to $platCheckIdx stay valid and push false.
$sgInstrs[$platCheckIdx].OpCode = [Mono.Cecil.Cil.OpCodes]::Ldc_I4_0
$sgInstrs[$platCheckIdx].Operand = $null
for ($i = $platCheckIdx + 1; $i -lt $stPackedIdx; $i++) {
    $sgInstrs[$i].OpCode = [Mono.Cecil.Cil.OpCodes]::Nop
    $sgInstrs[$i].Operand = $null
}
Write-Host "Patched MetagameManager::StartGame to force MetaGameScene::usingPackedAssets = false"

# Also directly neutralize QuestSpritesheetLoader::Awake and AdventureMetagameManager::SetupSpritesheets
# because PC spritesheets bundle ships full atlas sheets (Forest/Mountain/Ruins/Dungeon/Wasteland/Tutorial/Silveroak/Arena)
# instead of per-quest packed sheets (e.g. IntroTutorial-hd).
foreach ($pair in @(
    @("Ironhide.Legends.View.Game.Level.QuestSpritesheetLoader", "Awake"),
    @("Ironhide.Legends.View.AdventureMetagame.AdventureMetagameManager", "SetupSpritesheets")
)) {
    $tp = $mod.Types | Where-Object { $_.FullName -eq $pair[0] }
    $mt = $tp.Methods | Where-Object { $_.Name -eq $pair[1] -and $_.HasBody }
    if ($mt) {
        $mt.Body.Variables.Clear()
        $mt.Body.ExceptionHandlers.Clear()
        $mt.Body.Instructions.Clear()
        $mt.Body.Instructions.Add($mt.Body.GetILProcessor().Create([Mono.Cecil.Cil.OpCodes]::Ret))
        Write-Host "Neutralized $($pair[0])::$($pair[1])"
    }
}

# Null-check MonoSingleton<AchievementListener>.Instance in UIAchievements::Start
$uiAchType = $mod.Types | Where-Object { $_.FullName -eq "Ironhide.Legends.View.Metagame.Screens.Achievements.UIAchievements" }
$uiAchStart = $uiAchType.Methods | Where-Object { $_.Name -eq "Start" -and $_.HasBody }
if ($uiAchStart) {
    $ail = $uiAchStart.Body.GetILProcessor()
    $ai = $uiAchStart.Body.Instructions
    if ($ai.Count -ge 8 -and $ai[0].OpCode -eq [Mono.Cecil.Cil.OpCodes]::Call -and $ai[4].OpCode -eq [Mono.Cecil.Cil.OpCodes]::Callvirt) {
        $origLdarg0 = $ai[1]
        $invokeLdarg0 = $ai[5]
        $ail.InsertAfter($ai[0], $ail.Create([Mono.Cecil.Cil.OpCodes]::Br_S, $invokeLdarg0))
        $ail.InsertAfter($ai[0], $ail.Create([Mono.Cecil.Cil.OpCodes]::Pop))
        $ail.InsertAfter($ai[0], $ail.Create([Mono.Cecil.Cil.OpCodes]::Brtrue_S, $origLdarg0))
        $ail.InsertAfter($ai[0], $ail.Create([Mono.Cecil.Cil.OpCodes]::Dup))
        Write-Host "Patched UIAchievements::Start null-check on AchievementListener.Instance"
    }
}

# Prevent ArgumentOutOfRangeException on rapid double-tap in UIProgressionHelpPopup::Next
$helpType = $mod.Types | Where-Object { $_.FullName -eq "Ironhide.Legends.View.Metagame.Screens.ProgressionHelp.UIProgressionHelpPopup" }
$helpNext = $helpType.Methods | Where-Object { $_.Name -eq "Next" -and $_.HasBody }
if ($helpNext) {
    foreach ($ins in $helpNext.Body.Instructions) {
        if ($ins.OpCode -eq [Mono.Cecil.Cil.OpCodes]::Bne_Un_S) {
            $ins.OpCode = [Mono.Cecil.Cil.OpCodes]::Blt_S
            Write-Host "Patched UIProgressionHelpPopup::Next bounds check (bne.un -> blt)"
            break
        }
    }
}

$asm.Write($tempDll)
$asm.Dispose()
Move-Item -Force $tempDll $targetDll
Write-Host "Patched Ironhide.Legends.dll successfully -> $targetDll"
