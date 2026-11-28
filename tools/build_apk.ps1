param(
    [string]$ProjectDir = "",
    [string]$OutputApk = "",
    [string]$AndroidPlayerDir = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $ProjectDir) { $ProjectDir = Join-Path $repoRoot "AndroidProject" }
if (-not $OutputApk) { $OutputApk = Join-Path $repoRoot "build\LegendsOfKingdomRush.apk" }

if (-not $AndroidPlayerDir) {
    $candidates = @()
    if ($env:UNITY_ANDROID_PLAYER) { $candidates += $env:UNITY_ANDROID_PLAYER }
    $hubMatches = Get-ChildItem "C:\Program Files\Unity\Hub\Editor\2020.3.*\Editor\Data\PlaybackEngines\AndroidPlayer" -Directory -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending
    foreach ($m in $hubMatches) { $candidates += $m.FullName }
    foreach ($c in $candidates) {
        if ($c -and (Test-Path (Join-Path $c "OpenJDK\bin\java.exe")) -and (Test-Path (Join-Path $c "SDK"))) {
            $AndroidPlayerDir = $c
            break
        }
    }
}
$ap = $AndroidPlayerDir
if (-not $ap -or -not (Test-Path $ap)) {
    throw "Unity AndroidPlayer directory not found. Pass -AndroidPlayerDir or install Unity 2020.3.x with Android Build Support (OpenJDK + Android SDK)."
}
$java = "$ap\OpenJDK\bin\java.exe"
$gradleJar = (Get-ChildItem "$ap\Tools\gradle\lib\gradle-launcher-*.jar" | Select-Object -First 1).FullName
if (-not (Test-Path $java) -or -not $gradleJar) {
    throw "Could not find Unity AndroidPlayer OpenJDK or Gradle launcher jar under $ap"
}

$env:JAVA_HOME = "$ap\OpenJDK"
$env:ANDROID_SDK_ROOT = "$ap\SDK"
$env:ANDROID_HOME = "$ap\SDK"

Write-Host "Using Gradle: $gradleJar"
& $java -Xmx4096M -classpath $gradleJar org.gradle.launcher.GradleMain --no-daemon -p $ProjectDir :launcher:assembleDebug
if ($LASTEXITCODE -ne 0) {
    throw "Gradle assembleDebug failed with exit code $LASTEXITCODE"
}

$builtApk = Join-Path $ProjectDir "launcher\build\outputs\apk\debug\launcher-debug.apk"
if (-not (Test-Path $builtApk)) {
    $found = Get-ChildItem (Join-Path $ProjectDir "launcher\build\outputs\apk") -Recurse -Filter "*.apk" | Select-Object -First 1
    if (-not $found) { throw "No APK found under launcher\build\outputs\apk" }
    $builtApk = $found.FullName
}

$outDir = Split-Path -Parent $OutputApk
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }
Copy-Item -Force $builtApk $OutputApk
$sizeMb = [math]::Round((Get-Item $OutputApk).Length / 1MB, 2)
Write-Host "Built APK ($sizeMb MB) -> $OutputApk"

# Verify all AssetBundles inside APK are STORED uncompressed (compress_type == 0)
@'
import sys, zipfile
apk = sys.argv[1]
with zipfile.ZipFile(apk, "r") as z:
    bundles = [i for i in z.infolist() if i.filename.startswith("assets/AssetBundles/Android/")]
    print(f"APK AssetBundle entries ({len(bundles)}):")
    compressed = []
    for b in sorted(bundles, key=lambda x: x.filename):
        print(f"  {b.filename}: size={b.file_size} compress_type={b.compress_type}")
        if b.compress_type != 0:
            compressed.append(b.filename)
    if not bundles:
        raise RuntimeError("No AssetBundles found inside APK!")
    if compressed:
        raise RuntimeError(f"AssetBundles are compressed (AssetBundle.LoadFromFile will fail!): {compressed}")
print("Verified: all APK AssetBundles are uncompressed (STORED).")
'@ | python - $OutputApk
