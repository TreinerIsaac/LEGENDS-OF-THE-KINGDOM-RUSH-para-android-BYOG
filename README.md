# Legends of Kingdom Rush — Android BYOG Launcher
<img width="2266" height="978" alt="image" src="https://github.com/user-attachments/assets/09e8b43a-e6b9-41ed-9ec6-dd0e4859e2ab" />
<img width="2264" height="973" alt="image" src="https://github.com/user-attachments/assets/8d67d35a-8c82-446f-8ad2-6fcdd127df75" />

<img width="2400" height="1080" alt="screen_15_final" src="https://github.com/user-attachments/assets/95059fd8-3efd-476a-9b49-903bc173eb4b" />

Play your legitimate Steam copy of **Legends of Kingdom Rush** (`PC / Windows`) natively on Android (`armeabi-v7a`, Mono, OpenGL ES 3 / Vulkan) using a pure **Bring-Your-Own-Game (BYOG) Android Launcher** — or optionally pre-build a standalone APK on Windows.

> **Legal Notice (BYOG)**
> This repository contains **zero** copyrighted game assets, DLLs, textures, audio, ripped shaders, or APKs. Both the Android Launcher APK (`build/LOK-BYOG-Launcher.apk`) and the source repository contain only open-source tooling, clean Unity `2020.3` runtime libraries, cleanly compiled Android shaders, and type schemas. You must own the game on Steam and supply your own local `Legends of Kingdom Rush` installation.

---

## Mode 1: Android BYOG Launcher APK (Recommended)

Install a lightweight (~29 MB) clean launcher APK on your phone, import your Steam game folder (`legends_Data`) or `.zip` archive directly on Android, and let the phone convert everything locally into a private `STORED` OBB (`files/game_obb/main.1.com.byog.loklauncher.obb`) with zero PC scripts required after installing the launcher.

### How On-Device Conversion Works

1. **Launcher UI & Service (`launcher_src/android/`)**
   - `LauncherActivity` lets you pick your `Legends of Kingdom Rush` folder, `legends_Data` folder, or `.zip` archive via Android's Storage Access Framework (`ACTION_OPEN_DOCUMENT_TREE` / `ACTION_OPEN_DOCUMENT`).
   - `PatcherService` runs in a dedicated `:patcher` process with a foreground notification so conversion survives backgrounding.
   - `ByogGameActivity` runs in a `:game` process and overrides `getObbDir()` / `getObbDirs()` so Unity mounts the locally generated private OBB transparently (`jar:file://.../main.1.com.byog.loklauncher.obb!/assets`).
2. **Embedded Mono C# Patcher (`launcher_src/patcher_cs/`) + Native ARMv7 LZ4 Bridge (`launcher_src/native/`)**
   - **`IlPatcher.cs`** uses `Unity.Cecil.dll` (`Mono.Cecil`) on-device to apply the 7 required Android IL patches to `Ironhide.Legends.dll`.
   - **`UnityBinary.cs` + `DxtDecoder.cs`** parses `SerializedFile` (v22) & `UnityBundleFile` (`UnityFS` v7) via `byog_schema.bin` (compact Unity 2020.3 schema table), decodes desktop DXT1/DXT5 textures to `RGBA32`, swaps Windows DXBC shaders for precompiled Android shader blobs (`compiled_android_shaders`), and rewrites `AssetBundle` targets to Android (`BuildTarget.Android`).
   - **`libbyogpatcher.so`** hosts embedded Mono and fast ARMv7 native LZ4 block compression/decompression (`lz4_codec.c` + `byog_jni.cpp`) plus a zero-copy prefix fast-path for huge texture/audio bundles (`images`, `spritesheets`, `sounds`), completing full on-device conversion in seconds.
   - **`ByogPatcher.cs` (`StoredZipWriter`)** writes a strict uncompressed (`STORED`) ZIP-compatible `.obb` required by `libunity.so`.

### Using the Launcher on Android

1. Install **`LOK-BYOG-Launcher.apk`** on your Android phone (must support 32-bit `armeabi-v7a` ABI).
2. Copy your Steam `Legends of Kingdom Rush` folder (or a `.zip` containing `legends_Data/`) onto your phone's internal storage (e.g. `Download/`).
3. Open **LOK BYOG Launcher**, tap **Import from Steam Folder (legends_Data)** or **Import from .zip Archive**, and wait for conversion to reach `100%`.
4. Tap **Play Game** — converted game files are stored privately inside the app and can be launched anytime without re-converting (and cleared anytime via **Delete Converted Data**).

### Building `LOK-BYOG-Launcher.apk` from Source (Windows)

```powershell
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Build the clean Android BYOG Launcher APK (~29 MB, zero copyrighted assets)
powershell -ExecutionPolicy Bypass -File .\build_launcher.ps1

# Optional: install directly onto a connected ADB device (skipping Unity Gradle export on rebuilds)
powershell -ExecutionPolicy Bypass -File .\build_launcher.ps1 -SkipUnityBuild -Install
```

Output APK is written to `build\LOK-BYOG-Launcher.apk`.

---

## Mode 2: Standalone PC BYOG Builder (Optional)

If you prefer patching on Windows and installing an all-in-one APK:

1. **Clean Unity Shader & Template Compiler (`ShaderBuilder/`)**
   - Extracts TextMeshPro shaders from `com.unity.textmeshpro` and compiles Android GLES3/Vulkan shaders into `compiled_android_shaders`.
2. **Managed IL Patcher ([`tools/patch_managed.ps1`](tools/patch_managed.ps1))** & **Asset/Bundle Converter ([`tools/patch_assets.py`](tools/patch_assets.py))**
   - Applies the same managed IL patches, DXT→RGBA32 decoding, shader swaps, and `BuildTarget.Android` bundle conversion on PC.
3. **Gradle APK Assembler ([`tools/build_apk.ps1`](tools/build_apk.ps1))**
   - Produces a standalone debug APK with `STORED` AssetBundles.

```powershell
powershell -ExecutionPolicy Bypass -File .\build_byog.ps1 `
    -GameDir "C:\Program Files (x86)\Steam\steamapps\common\Legends of Kingdom Rush" `
    -UnityExe "C:\Program Files\Unity\Hub\Editor\2020.3.12f1\Editor\Unity.exe" `
    -Install
```

Output APK is written to `build\LegendsOfKingdomRush.apk`.

## Requirements (Building from Source)

- **Windows 10/11**
- **Unity `2020.3.x`** (tested with `2020.3.12f1`) via Unity Hub, with **Android Build Support** (`OpenJDK` + `Android SDK & NDK Tools`)
- **Python 3.9+** with `pip install -r requirements.txt` (`UnityPy`, `Pillow`)
- **Steam copy of Legends of Kingdom Rush** *(only needed at build time for Mode 2, or copied directly to the phone for Mode 1)*
- *(Optional)* Android SDK `adb` in `PATH` if using `-Install`

## Repository Structure

- `build_launcher.ps1` — Clean Android BYOG Launcher APK builder (`launcher_src/` + NDK + Mono C# + Gradle)
- `launcher_src/android/` — Android UI (`LauncherActivity`, `PatcherService`, `ByogGameActivity`, `ByogNative`)
- `launcher_src/native/` — Native ARMv7 JNI/Mono/LZ4 bridge (`libbyogpatcher.so` sources)
- `launcher_src/patcher_cs/` — On-device C# patcher (`ByogPatcher.cs`, `IlPatcher.cs`, `UnityBinary.cs`, `DxtDecoder.cs`, `Lz4Codec.cs`)
- `tools/export_byog_schema.py` — Exports compact Unity `2020.3` type-tree schema table (`byog_schema.bin`)
- `build_byog.ps1` — Standalone PC BYOG orchestrator script
- `ShaderBuilder/` — Minimal Unity `2020.3` project (`BuildAndroid.cs`, `Packages/`, `ProjectSettings/`)
- `tools/create_all_shaders.py` — TMP UPM shader extractor + Android shader generator
- `tools/patch_managed.ps1` — PC Managed assembly copier & `Mono.Cecil` IL patcher
- `tools/patch_assets.py` — PC UnityPy asset/shader/texture/bundle/icon converter
- `tools/build_apk.ps1` — PC Gradle APK builder & uncompressed AssetBundle verifier
- `requirements.txt` — Python dependencies (`UnityPy`, `Pillow`)

## Notes

- **ARMv7 / Mono**: Built as `armeabi-v7a` Mono so the game's original managed assemblies run without recompiling C# source to IL2CPP. Supported on Android `6–15+` devices with 32-bit ABI compatibility. Devices strictly restricted to `arm64-v8a`-only cannot load 32-bit `libunity.so` / `libmono*.so`.
- **Uncompressed AssetBundles / OBB**: Both modes ensure Unity AssetBundles (`images`, `scenario`, `scenes`, `sounds`, `spritesheets`, `stuff`, `templates`, `units`) are stored uncompressed (`STORED`) so `AssetBundle.LoadFromFile` / OBB mounting succeeds cleanly.
