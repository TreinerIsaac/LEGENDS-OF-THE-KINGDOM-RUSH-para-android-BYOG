param(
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
$launcherProject = Join-Path $repoRoot "LauncherProject"
if (-not $OutputApk) {
    $OutputApk = Join-Path $repoRoot "build\LOK-BYOG-Launcher.apk"
}

function Find-UnityToolchain {
    param([string]$ExplicitExe)
    $candidates = @()
    if ($ExplicitExe) { $candidates += $ExplicitExe }
    if ($env:UNITY_EXE) { $candidates += $env:UNITY_EXE }
    $editors = Get-ChildItem "C:\Program Files\Unity\Hub\Editor\2020.3.*\Editor\Unity.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending
    foreach ($e in $editors) { $candidates += $e.FullName }

    foreach ($c in ($candidates | Select-Object -Unique)) {
        if (-not ($c -and (Test-Path $c))) { continue }
        $edData = Join-Path (Split-Path -Parent $c) "Data"
        $ap = Join-Path $edData "PlaybackEngines\AndroidPlayer"
        $monoExe = Join-Path $edData "MonoBleedingEdge\bin\mono.exe"
        $cscExe = Join-Path $edData "MonoBleedingEdge\lib\mono\4.5\csc.exe"
        $cecil = Join-Path $edData "Managed\Unity.Cecil.dll"
        $ndkBin = Join-Path $ap "NDK\toolchains\llvm\prebuilt\windows-x86_64\bin"
        if ((Test-Path (Join-Path $ap "OpenJDK\bin\java.exe")) -and
            (Test-Path (Join-Path $ap "SDK")) -and
            (Test-Path (Join-Path $ndkBin "clang++.exe")) -and
            (Test-Path $monoExe) -and (Test-Path $cscExe) -and (Test-Path $cecil)) {
            return @{
                Exe = (Resolve-Path $c).Path
                AndroidPlayer = $ap
                NdkBin = $ndkBin
                MonoExe = $monoExe
                CscExe = $cscExe
                CecilPath = $cecil
            }
        }
    }
    return $null
}

function Invoke-UnityBatch {
    param([string]$UnityPath, [string[]]$UnityArgs, [string]$LogFile)
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LogFile) | Out-Null
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $UnityPath
    $psi.Arguments = ($UnityArgs -join " ")
    $psi.UseShellExecute = $false
    $proc = [System.Diagnostics.Process]::Start($psi)
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
        if (Test-Path $LogFile) { Get-Content $LogFile -Tail 40 }
        throw "Unity batchmode failed with exit code $($proc.ExitCode). See $LogFile"
    }
}

Write-Host "=== Legends of Kingdom Rush - Android BYOG Launcher Builder ===" -ForegroundColor Cyan

& $PythonExe -c "import UnityPy, PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Missing Python packages (UnityPy / Pillow). Run: pip install -r requirements.txt"
}

$unity = Find-UnityToolchain $UnityExe
if (-not $unity) {
    throw "Could not find Unity 2020.3.x with Android Build Support (OpenJDK + Android SDK + NDK + Mono)."
}
Write-Host "[1/6] Unity Toolchain: $($unity.Exe)"

if (-not $SkipUnityBuild) {
    $tmpPkg = Get-ChildItem (Join-Path $shaderBuilder "Library\PackageCache\com.unity.textmeshpro*\Package Resources\TMP Essential Resources.unitypackage") -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $tmpPkg) {
        Write-Host "[2a/6] Restoring ShaderBuilder package cache..."
        $logInit = Join-Path $shaderBuilder "Logs\upm_init.log"
        Invoke-UnityBatch -UnityPath $unity.Exe -LogFile $logInit -UnityArgs @(
            "-batchmode", "-nographics", "-quit", "-buildTarget", "Android",
            "-projectPath", "`"$shaderBuilder`"", "-logFile", "`"$logInit`""
        )
    }

    Write-Host "[2/6] Extracting TMPro & generating Android shaders..."
    & $PythonExe (Join-Path $repoRoot "tools\create_all_shaders.py") --shader-dir (Join-Path $shaderBuilder "Assets\GameShaders")
    if ($LASTEXITCODE -ne 0) { throw "create_all_shaders.py failed." }

    Write-Host "[2b/6] Compiling Android shader bundle..."
    $logShaders = Join-Path $shaderBuilder "Logs\unity_shaders.log"
    Invoke-UnityBatch -UnityPath $unity.Exe -LogFile $logShaders -UnityArgs @(
        "-batchmode", "-nographics", "-quit", "-buildTarget", "Android",
        "-projectPath", "`"$shaderBuilder`"", "-executeMethod", "BuildAndroid.BuildShadersBundle", "-logFile", "`"$logShaders`""
    )

    Write-Host "[2c/6] Exporting clean Unity Android Gradle template..."
    $logExport = Join-Path $shaderBuilder "Logs\unity_export.log"
    Invoke-UnityBatch -UnityPath $unity.Exe -LogFile $logExport -UnityArgs @(
        "-batchmode", "-nographics", "-quit", "-buildTarget", "Android",
        "-projectPath", "`"$shaderBuilder`"", "-executeMethod", "BuildAndroid.ExportGradle", "-logFile", "`"$logExport`""
    )
} else {
    Write-Host "[2/6] Using existing ExportedGradle & compiled_android_shaders (-SkipUnityBuild)."
}

if (-not (Test-Path $exportDir)) { throw "ExportedGradle not found at $exportDir" }
if (-not (Test-Path $compiledBundle)) { throw "compiled_android_shaders not found at $compiledBundle" }

Write-Host "[3/6] Staging LauncherProject & clean runtime base assets..."
if (-not (Test-Path $launcherProject)) { New-Item -ItemType Directory -Force -Path $launcherProject | Out-Null }
robocopy $exportDir $launcherProject /MIR /XD build .gradle "unityLibrary\src\main\assets\bin" | Out-Null
$rc = $LASTEXITCODE; $global:LASTEXITCODE = 0
if ($rc -ge 8) { throw "robocopy ExportedGradle -> LauncherProject failed ($rc)" }

$unityAssetsDir = Join-Path $launcherProject "unityLibrary\src\main\assets"
if (Test-Path (Join-Path $unityAssetsDir "bin")) { Remove-Item (Join-Path $unityAssetsDir "bin") -Recurse -Force }
if (Test-Path (Join-Path $unityAssetsDir "AssetBundles")) { Remove-Item (Join-Path $unityAssetsDir "AssetBundles") -Recurse -Force }

$byogBaseDir = Join-Path $unityAssetsDir "byog\base"
$byogPatcherDir = Join-Path $unityAssetsDir "byog\patcher"
New-Item -ItemType Directory -Force -Path (Join-Path $byogBaseDir "Resources"), (Join-Path $byogBaseDir "Managed"), $byogPatcherDir | Out-Null

$expData = Join-Path $exportDir "unityLibrary\src\main\assets\bin\Data"
Copy-Item -Force $compiledBundle (Join-Path $byogBaseDir "compiled_android_shaders")
Copy-Item -Force (Join-Path $expData "Resources\unity_builtin_extra") (Join-Path $byogBaseDir "Resources\unity_builtin_extra")
Copy-Item -Force (Join-Path $expData "unity default resources") (Join-Path $byogBaseDir "unity default resources")
Copy-Item -Force (Join-Path $expData "boot.config") (Join-Path $byogBaseDir "boot.config")
Copy-Item -Force (Join-Path $expData "globalgamemanagers") (Join-Path $byogBaseDir "globalgamemanagers")
Copy-Item -Force (Join-Path $expData "ScriptingAssemblies.json") (Join-Path $byogBaseDir "ScriptingAssemblies.json")
Copy-Item -Force (Join-Path $expData "Managed\*.dll") (Join-Path $byogBaseDir "Managed")

& $PythonExe (Join-Path $repoRoot "tools\export_byog_schema.py") --out (Join-Path $byogBaseDir "byog_schema.bin")
if ($LASTEXITCODE -ne 0) { throw "export_byog_schema.py failed." }

Write-Host "[4/6] Compiling ByogPatcher.dll & native libbyogpatcher.so (armeabi-v7a)..."
$patcherSrcDir = Join-Path $repoRoot "launcher_src\patcher_cs"
$expManaged = Join-Path $expData "Managed"
& $unity.MonoExe $unity.CscExe -nologo -noconfig -nostdlib+ -target:library -optimize+ `
    "-out:$(Join-Path $byogPatcherDir 'ByogPatcher.dll')" `
    "-r:$(Join-Path $expManaged 'mscorlib.dll')" `
    "-r:$(Join-Path $expManaged 'System.dll')" `
    "-r:$(Join-Path $expManaged 'System.Core.dll')" `
    "-r:$($unity.CecilPath)" `
    (Join-Path $patcherSrcDir "Lz4Codec.cs") `
    (Join-Path $patcherSrcDir "DxtDecoder.cs") `
    (Join-Path $patcherSrcDir "UnityBinary.cs") `
    (Join-Path $patcherSrcDir "IlPatcher.cs") `
    (Join-Path $patcherSrcDir "ByogPatcher.cs")
if ($LASTEXITCODE -ne 0) { throw "ByogPatcher.dll compile failed." }
Copy-Item -Force $unity.CecilPath (Join-Path $byogPatcherDir "Unity.Cecil.dll")

$nativeSrcDir = Join-Path $repoRoot "launcher_src\native"
$nativeOutDir = Join-Path $launcherProject "launcher\src\main\jniLibs\armeabi-v7a"
New-Item -ItemType Directory -Force -Path $nativeOutDir | Out-Null
$objLz4 = Join-Path $launcherProject "lz4_codec.o"
$outSo = Join-Path $nativeOutDir "libbyogpatcher.so"
& (Join-Path $unity.NdkBin "clang.exe") --target=armv7a-linux-androideabi22 -fno-addrsig -c -O3 -fPIC (Join-Path $nativeSrcDir "lz4_codec.c") -o $objLz4
if ($LASTEXITCODE -ne 0) { throw "lz4_codec.c compile failed." }
& (Join-Path $unity.NdkBin "clang++.exe") --target=armv7a-linux-androideabi22 -fno-addrsig -stdlib=libc++ -shared -O3 -fPIC -static-libstdc++ (Join-Path $nativeSrcDir "byog_jni.cpp") $objLz4 -llog -ldl -o $outSo
if ($LASTEXITCODE -ne 0) { throw "libbyogpatcher.so link failed." }
Remove-Item -Force $objLz4
& (Join-Path $unity.NdkBin "arm-linux-androideabi-strip.exe") --strip-unneeded $outSo
if ($LASTEXITCODE -ne 0) { throw "strip failed." }

Write-Host "[5/6] Wiring Android Launcher UI, OBB host, manifests & clean icon..."
$androidSrc = Join-Path $repoRoot "launcher_src\android"
$launcherJavaDst = Join-Path $launcherProject "launcher\src\main\java\com\byog\loklauncher"
$unityJavaDst = Join-Path $launcherProject "unityLibrary\src\main\java\com\unity3d\player"
New-Item -ItemType Directory -Force -Path $launcherJavaDst, $unityJavaDst | Out-Null
Copy-Item -Force (Join-Path $androidSrc "java\com\byog\loklauncher\*.java") $launcherJavaDst
Copy-Item -Force (Join-Path $androidSrc "java\com\unity3d\player\ByogGameActivity.java") $unityJavaDst
Copy-Item -Force (Join-Path $androidSrc "res\values\strings.xml") (Join-Path $launcherProject "launcher\src\main\res\values\strings.xml")

# Generate clean custom BYOG geometric launcher icon (zero copyrighted artwork)
@'
import os, sys
from PIL import Image, ImageDraw

res_dir = sys.argv[1]
os.makedirs(res_dir, exist_ok=True)
bg = (22, 16, 14, 255)
gold = (212, 155, 42, 255)
dark_gold = (138, 94, 22, 255)
cream = (244, 226, 184, 255)

def draw_shield(size, with_bg):
    img = Image.new("RGBA", (size, size), bg if with_bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = size // 2, size // 2
    s = int(size * 0.28)
    shield = [(cx - s, cy - s), (cx + s, cy - s), (cx + s, cy + int(s * 0.15)), (cx, cy + int(s * 1.1)), (cx - s, cy + int(s * 0.15))]
    d.polygon(shield, fill=dark_gold, outline=gold)
    s2 = int(s * 0.80)
    inner = [(cx - s2, cy - s2), (cx + s2, cy - s2), (cx + s2, cy + int(s2 * 0.12)), (cx, cy + int(s2 * 1.05)), (cx - s2, cy + int(s2 * 0.12))]
    d.polygon(inner, fill=(38, 27, 22, 255), outline=gold)
    # Play triangle inside shield
    pt = int(s2 * 0.45)
    d.polygon([(cx - int(pt * 0.6), cy - pt), (cx + pt, cy), (cx - int(pt * 0.6), cy + pt)], fill=cream)
    return img

Image.new("RGBA", (432, 432), bg).save(os.path.join(res_dir, "ic_launcher_background.png"))
draw_shield(432, False).save(os.path.join(res_dir, "ic_launcher_foreground.png"))
draw_shield(192, True).save(os.path.join(res_dir, "app_icon.png"))
'@ | python - (Join-Path $launcherProject "launcher\src\main\res\mipmap-mdpi")
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed." }

# Update launcher/build.gradle
$lGradle = Join-Path $launcherProject "launcher\build.gradle"
$lgText = Get-Content $lGradle -Raw
$lgText = $lgText.Replace("applicationId 'com.ironhidegames.legends'", "applicationId 'com.byog.loklauncher'")
$lgText = [regex]::Replace($lgText, "noCompress\s*=.*", "noCompress = ['.unity3d']")
[System.IO.File]::WriteAllText($lGradle, $lgText, [System.Text.UTF8Encoding]::new($false))

# Rewrite launcher & unityLibrary manifests cleanly
$launcherManifest = @"
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.byog.loklauncher" android:installLocation="preferExternal">
  <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
  <supports-screens android:smallScreens="true" android:normalScreens="true" android:largeScreens="true" android:xlargeScreens="true" android:anyDensity="true" />
  <application android:extractNativeLibs="true" android:label="@string/app_name" android:icon="@mipmap/app_icon">
    <activity android:name="com.byog.loklauncher.LauncherActivity"
              android:exported="true"
              android:theme="@android:style/Theme.DeviceDefault.NoActionBar"
              android:configChanges="orientation|screenSize|keyboardHidden">
      <intent-filter>
        <action android:name="android.intent.action.MAIN" />
        <category android:name="android.intent.category.LAUNCHER" />
      </intent-filter>
    </activity>
    <service android:name="com.byog.loklauncher.PatcherService"
             android:exported="false"
             android:process=":patcher"
             android:foregroundServiceType="dataSync" />
  </application>
</manifest>
"@
[System.IO.File]::WriteAllText((Join-Path $launcherProject "launcher\src\main\AndroidManifest.xml"), $launcherManifest, [System.Text.UTF8Encoding]::new($false))

$unityManifest = @"
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.unity3d.player">
  <application>
    <activity android:name="com.unity3d.player.ByogGameActivity"
              android:exported="false"
              android:process=":game"
              android:theme="@style/UnityThemeSelector"
              android:screenOrientation="sensorLandscape"
              android:launchMode="singleTask"
              android:configChanges="mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|fontScale|layoutDirection|density"
              android:hardwareAccelerated="false">
      <meta-data android:name="unityplayer.UnityActivity" android:value="true" />
      <meta-data android:name="android.notch_support" android:value="true" />
    </activity>
    <meta-data android:name="unity.splash-mode" android:value="0" />
    <meta-data android:name="unity.splash-enable" android:value="True" />
    <meta-data android:name="notch.config" android:value="portrait|landscape" />
    <meta-data android:name="unity.build-id" android:value="lok-byog-obb-v1" />
  </application>
  <uses-feature android:glEsVersion="0x00030000" />
  <uses-feature android:name="android.hardware.vulkan.version" android:required="false" />
  <uses-feature android:name="android.hardware.touchscreen" android:required="false" />
  <uses-feature android:name="android.hardware.touchscreen.multitouch" android:required="false" />
  <uses-feature android:name="android.hardware.touchscreen.multitouch.distinct" android:required="false" />
</manifest>
"@
[System.IO.File]::WriteAllText((Join-Path $launcherProject "unityLibrary\src\main\AndroidManifest.xml"), $unityManifest, [System.Text.UTF8Encoding]::new($false))

Write-Host "[6/6] Building LOK-BYOG-Launcher.apk via Gradle..."
$ap = $unity.AndroidPlayer
$env:JAVA_HOME = "$ap\OpenJDK"
$env:ANDROID_SDK_ROOT = "$ap\SDK"
$env:ANDROID_HOME = "$ap\SDK"
$gradleJar = (Get-ChildItem "$ap\Tools\gradle\lib\gradle-launcher-*.jar" | Select-Object -First 1).FullName
& "$ap\OpenJDK\bin\java.exe" -Xmx4096M -classpath $gradleJar org.gradle.launcher.GradleMain --no-daemon -p $launcherProject :launcher:assembleDebug
if ($LASTEXITCODE -ne 0) { throw "Gradle assembleDebug failed." }

$builtApk = Join-Path $launcherProject "launcher\build\outputs\apk\debug\launcher-debug.apk"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $OutputApk) | Out-Null
Copy-Item -Force $builtApk $OutputApk
$sizeMb = [math]::Round((Get-Item $OutputApk).Length / 1MB, 2)
Write-Host "Built Launcher APK ($sizeMb MB) -> $OutputApk" -ForegroundColor Green

# Verify APK contains zero copyrighted game DLLs/bundles
@'
import sys, zipfile
apk = sys.argv[1]
with zipfile.ZipFile(apk, "r") as z:
    names = z.namelist()
    bad = [n for n in names if "Ironhide" in n or "AssetBundles/" in n or n.endswith(("resources.assets", "sharedassets0.assets", "level0"))]
    assert not bad, f"Unexpected game files inside launcher APK: {bad}"
    req = [
        "lib/armeabi-v7a/libbyogpatcher.so",
        "lib/armeabi-v7a/libunity.so",
        "lib/armeabi-v7a/libmonobdwgc-2.0.so",
        "assets/byog/base/compiled_android_shaders",
        "assets/byog/base/byog_schema.bin",
        "assets/byog/patcher/ByogPatcher.dll",
        "assets/byog/patcher/Unity.Cecil.dll",
    ]
    missing = [r for r in req if r not in names]
    assert not missing, f"Missing required launcher assets: {missing}"
print(f"Verified clean Launcher APK ({len(names)} zip entries, 0 game assets).")
'@ | python - $OutputApk
if ($LASTEXITCODE -ne 0) { throw "Launcher APK audit failed." }

if ($Install) {
    if ($DeviceId) { & adb -s $DeviceId install -r $OutputApk }
    else { & adb install -r $OutputApk }
    if ($LASTEXITCODE -ne 0) { throw "adb install failed." }
}
