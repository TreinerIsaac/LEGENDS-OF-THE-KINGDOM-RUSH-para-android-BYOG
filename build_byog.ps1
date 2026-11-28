param(
    [string]$GameDir = "",
    [string]$UnityExe = "",
    [string]$PythonExe = "python",
    [string]$OutputApk = "",
    [switch]$SkipUnityBuild,
    [switch]$Install,
    [string]$DeviceId = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = $PSScriptRoot
$shaderBuilder = Join-Path $repoRoot "ShaderBuilder"
$exportDir = Join-Path $shaderBuilder "ExportedGradle"
$compiledBundle = Join-Path $shaderBuilder "CompiledBundles\compiled_android_shaders"
$androidProject = Join-Path $repoRoot "AndroidProject"
if (-not $OutputApk) {
    $OutputApk = Join-Path $repoRoot "build\LegendsOfKingdomRush.apk"
}

function Find-GameDir {
    param([string]$ExplicitDir)
    $candidates = @()
    if ($ExplicitDir) { $candidates += $ExplicitDir }
    if ($env:LOK_GAME_DIR) { $candidates += $env:LOK_GAME_DIR }

    # Try Steam registry path + common drives/libraries
    try {
        $steamReg = (Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam" -ErrorAction SilentlyContinue).InstallPath
        if ($steamReg) {
            $candidates += (Join-Path $steamReg "steamapps\common\Legends of Kingdom Rush")
            $vdf = Join-Path $steamReg "steamapps\libraryfolders.vdf"
            if (Test-Path $vdf) {
                $vdfHits = Select-String -Path $vdf -Pattern '"path"\s+"([^"]+)"' -AllMatches
                foreach ($m in $vdfHits.Matches) {
                    $lib = $m.Groups[1].Value -replace "\\\\", "\"
                    $candidates += (Join-Path $lib "steamapps\common\Legends of Kingdom Rush")
                }
            }
        }
    } catch {}

    foreach ($drv in @("C", "D", "E", "F")) {
        $candidates += "${drv}:\SteamLibrary\steamapps\common\Legends of Kingdom Rush"
        $candidates += "${drv}:\Program Files (x86)\Steam\steamapps\common\Legends of Kingdom Rush"
    }

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path (Join-Path $c "legends_Data\Managed\Ironhide.Legends.dll"))) {
            return (Resolve-Path $c).Path
        }
    }
    return $null
}

function Find-UnityExe {
    param([string]$ExplicitExe)
    $candidates = @()
    if ($ExplicitExe) { $candidates += $ExplicitExe }
    if ($env:UNITY_EXE) { $candidates += $env:UNITY_EXE }

    $editors = Get-ChildItem "C:\Program Files\Unity\Hub\Editor\2020.3.*\Editor\Unity.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending
    foreach ($e in $editors) { $candidates += $e.FullName }

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path $c)) {
            $editorData = Join-Path (Split-Path -Parent $c) "Data"
            $ap = Join-Path $editorData "PlaybackEngines\AndroidPlayer"
            $cecil = Join-Path $editorData "Managed\Unity.Cecil.dll"
            if ((Test-Path (Join-Path $ap "OpenJDK\bin\java.exe")) -and (Test-Path (Join-Path $ap "SDK")) -and (Test-Path $cecil)) {
                return @{
                    Exe = (Resolve-Path $c).Path
                    AndroidPlayer = $ap
                    CecilPath = $cecil
                }
            }
        }
    }
    return $null
}

function Invoke-UnityBatch {
    param(
        [string]$UnityPath,
        [string[]]$UnityArgs,
        [string]$LogFile
    )
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LogFile) | Out-Null
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $UnityPath
    $psi.Arguments = ($UnityArgs -join " ")
    $psi.UseShellExecute = $false
    $proc = [System.Diagnostics.Process]::Start($psi)
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
        if (Test-Path $LogFile) {
            Write-Host "--- Unity log tail ($LogFile) ---" -ForegroundColor Yellow
            Get-Content $LogFile -Tail 40
        }
        throw "Unity batchmode failed with exit code $($proc.ExitCode). See $LogFile"
    }
}

Write-Host "=== Legends of Kingdom Rush - BYOG Android Builder ===" -ForegroundColor Cyan

# 1. Validate Steam installation
$resolvedGameDir = Find-GameDir $GameDir
if (-not $resolvedGameDir) {
    throw "Could not find 'Legends of Kingdom Rush' Steam folder. Pass -GameDir `"C:\path\to\Legends of Kingdom Rush`"."
}
$pcData = Join-Path $resolvedGameDir "legends_Data"
if (-not (Test-Path (Join-Path $pcData "StreamingAssets\AssetBundles\Windows\images"))) {
    throw "Steam Windows AssetBundles missing under $pcData\StreamingAssets\AssetBundles\Windows"
}
Write-Host "[1/6] Game source : $resolvedGameDir"

# 2. Validate Python dependencies
& $PythonExe -c "import UnityPy, PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Missing Python packages (UnityPy / Pillow). Run: pip install -r requirements.txt"
}

# 3. Validate Unity 2020.3 + AndroidPlayer (required for Gradle/Cecil; -SkipUnityBuild still needs AndroidPlayer SDK/JDK)
$unity = Find-UnityExe $UnityExe
if (-not $unity) {
    throw "Could not find Unity 2020.3.x with Android Build Support (OpenJDK + Android SDK). Install via Unity Hub or pass -UnityExe."
}
Write-Host "[2/6] Unity Editor: $($unity.Exe)"

if (-not $SkipUnityBuild) {
    $tmpPkg = Get-ChildItem (Join-Path $shaderBuilder "Library\PackageCache\com.unity.textmeshpro*\Package Resources\TMP Essential Resources.unitypackage") -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $tmpPkg) {
        Write-Host "[3a/6] Initializing ShaderBuilder package cache via Unity batchmode..."
        $logInit = Join-Path $shaderBuilder "Logs\upm_init.log"
        Invoke-UnityBatch -UnityPath $unity.Exe -LogFile $logInit -UnityArgs @(
            "-batchmode", "-nographics", "-quit",
            "-buildTarget", "Android",
            "-projectPath", "`"$shaderBuilder`"",
            "-logFile", "`"$logInit`""
        )
    }

    Write-Host "[3/6] Generating Android shaders and extracting TMPro shaders from UPM..."
    & $PythonExe (Join-Path $repoRoot "tools\create_all_shaders.py") --shader-dir (Join-Path $shaderBuilder "Assets\GameShaders")
    if ($LASTEXITCODE -ne 0) { throw "create_all_shaders.py failed." }

    Write-Host "[3b/6] Compiling Android shader AssetBundle via Unity..."
    $logShaders = Join-Path $shaderBuilder "Logs\unity_shaders.log"
    Invoke-UnityBatch -UnityPath $unity.Exe -LogFile $logShaders -UnityArgs @(
        "-batchmode", "-nographics", "-quit",
        "-buildTarget", "Android",
        "-projectPath", "`"$shaderBuilder`"",
        "-executeMethod", "BuildAndroid.BuildShadersBundle",
        "-logFile", "`"$logShaders`""
    )

    Write-Host "[3c/6] Exporting clean Unity 2020.3 Android Gradle template..."
    $logExport = Join-Path $shaderBuilder "Logs\unity_export.log"
    Invoke-UnityBatch -UnityPath $unity.Exe -LogFile $logExport -UnityArgs @(
        "-batchmode", "-nographics", "-quit",
        "-buildTarget", "Android",
        "-projectPath", "`"$shaderBuilder`"",
        "-executeMethod", "BuildAndroid.ExportGradle",
        "-logFile", "`"$logExport`""
    )
} else {
    Write-Host "[3/6] Skipping Unity shader/template generation (-SkipUnityBuild)."
}

if (-not (Test-Path $exportDir)) { throw "ExportedGradle not found at $exportDir" }
if (-not (Test-Path $compiledBundle)) { throw "compiled_android_shaders not found at $compiledBundle" }

# 4. Copy clean Gradle template -> AndroidProject and configure uncompressed AssetBundles
Write-Host "[4/6] Preparing AndroidProject and gradle.properties..."
if (-not (Test-Path $androidProject)) { New-Item -ItemType Directory -Force -Path $androidProject | Out-Null }
robocopy $exportDir $androidProject /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
$rc = $LASTEXITCODE
$global:LASTEXITCODE = 0
if ($rc -ge 8) { throw "robocopy ExportedGradle -> AndroidProject failed ($rc)" }

$gradlePropsPath = Join-Path $androidProject "gradle.properties"
$propsContent = Get-Content $gradlePropsPath -Raw
$bundleList = ".unity3d, images, scenario, scenes, sounds, spritesheets, stuff, templates, units, Android"
if ($propsContent -match "(?m)^unityStreamingAssets=.*$") {
    $propsContent = [regex]::Replace($propsContent, "(?m)^unityStreamingAssets=.*$", "unityStreamingAssets=$bundleList")
} else {
    $propsContent = $propsContent.TrimEnd() + "`nunityStreamingAssets=$bundleList`n"
}
Set-Content -Path $gradlePropsPath -Value $propsContent -NoNewline -Encoding UTF8

# 5. Patch Managed DLLs + Unity Assets/AssetBundles + Launcher Icon
Write-Host "[5/6] Patching Managed assemblies and converting PC assets to Android..."
& (Join-Path $repoRoot "tools\patch_managed.ps1") `
    -PcManaged (Join-Path $pcData "Managed") `
    -AndroidManaged (Join-Path $androidProject "unityLibrary\src\main\assets\bin\Data\Managed") `
    -CecilPath $unity.CecilPath

$global:LASTEXITCODE = 0
& $PythonExe (Join-Path $repoRoot "tools\patch_assets.py") `
    --pc-data $pcData `
    --export-dir $exportDir `
    --project-dir $androidProject `
    --compiled-bundle $compiledBundle `
    --extract-icon
if ($LASTEXITCODE -ne 0) { throw "patch_assets.py failed." }

# 6. Build APK and verify uncompressed AssetBundles
Write-Host "[6/6] Building APK via Gradle..."
& (Join-Path $repoRoot "tools\build_apk.ps1") `
    -ProjectDir $androidProject `
    -OutputApk $OutputApk `
    -AndroidPlayerDir $unity.AndroidPlayer

if ($Install) {
    Write-Host "Installing APK onto Android device via adb..." -ForegroundColor Cyan
    if ($DeviceId) {
        & adb -s $DeviceId install -r $OutputApk
    } else {
        & adb install -r $OutputApk
    }
    if ($LASTEXITCODE -ne 0) { throw "adb install failed." }
}

Write-Host "`nDONE! APK ready at: $OutputApk" -ForegroundColor Green
