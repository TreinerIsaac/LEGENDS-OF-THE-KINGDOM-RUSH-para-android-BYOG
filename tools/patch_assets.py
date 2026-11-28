import argparse
import copy
import glob
import json
import os
import shutil
import sys
import UnityPy
from UnityPy.enums import BuildTarget, TextureFormat
from UnityPy.files import SerializedFile
from UnityPy.helpers import TypeTreeHelper
from UnityPy.streams import EndianBinaryWriter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_typetree_bytes(tree, nodes, endian="<"):
    w = EndianBinaryWriter(endian=endian)
    TypeTreeHelper.write_typetree(tree, nodes, w)
    return w.bytes


def collect_android_shaders(compiled_shaders_path, ad_export_data):
    env_compiled = UnityPy.load(compiled_shaders_path)
    sample_shader_obj = next(o for o in env_compiled.objects if o.type.name == "Shader")
    shader_nodes = sample_shader_obj.serialized_type.nodes

    shaders_by_name = {}
    sources = [
        ("compiled_bundle", compiled_shaders_path),
        ("and_builtin", os.path.join(ad_export_data, "Resources", "unity_builtin_extra")),
        ("and_default", os.path.join(ad_export_data, "unity default resources")),
        ("and_resources", os.path.join(ad_export_data, "resources.assets")),
    ]
    for src_name, path in sources:
        if not os.path.exists(path):
            continue
        env = UnityPy.load(path)
        for o in env.objects:
            if o.type.name == "Shader":
                tree = o.read_typetree(nodes=shader_nodes)
                name = tree["m_ParsedForm"]["m_Name"] or tree.get("m_Name", "")
                if name and name not in shaders_by_name:
                    shaders_by_name[name] = (src_name, tree)
    return shader_nodes, shaders_by_name


def patch_shaders_in_env(env, shader_nodes, android_shaders, file_label):
    replaced = 0
    missing = []
    for o in env.objects:
        if o.type.name != "Shader":
            continue
        pc_tree = o.read_typetree(nodes=shader_nodes)
        name = pc_tree["m_ParsedForm"]["m_Name"] or pc_tree.get("m_Name", "")
        if name not in android_shaders:
            missing.append((file_label, o.path_id, name))
            continue
        _, ad_tree = android_shaders[name]
        merged = copy.deepcopy(ad_tree)
        # Preserve original PC object's local/external Shader PPtr dependencies & non-modifiable textures
        merged["m_Dependencies"] = copy.deepcopy(pc_tree.get("m_Dependencies", []))
        merged["m_NonModifiableTextures"] = copy.deepcopy(pc_tree.get("m_NonModifiableTextures", []))
        merged["m_ParsedForm"]["m_Name"] = pc_tree["m_ParsedForm"]["m_Name"]
        raw = write_typetree_bytes(merged, shader_nodes, endian=o.assets_file.header.endian)
        o.set_raw_data(raw)
        replaced += 1
    return replaced, missing


def convert_dxt_textures(env, file_label):
    converted = []
    for o in env.objects:
        if o.type.name != "Texture2D":
            continue
        tx = o.read()
        fmt = int(tx.m_TextureFormat)
        if fmt in (10, 12, 24, 25, 26, 27, 28, 29):
            img = tx.image.copy()
            tx.m_MipCount = 1
            if getattr(tx, "m_StreamData", None) is not None:
                tx.m_StreamData.path = ""
                tx.m_StreamData.offset = 0
                tx.m_StreamData.size = 0
            tx.set_image(img, target_format=TextureFormat.RGBA32, mipmap_count=1)
            tx.save()
            converted.append((file_label, o.path_id, tx.m_Name, fmt))
    return converted


def detect_unity_version(ad_ggm_path):
    ad_env = UnityPy.load(ad_ggm_path)
    for f in ad_env.files.values():
        if isinstance(f, SerializedFile) and getattr(f, "unity_version", None):
            return f.unity_version
    return "2020.3.12f1"


def set_android_target(env, unity_version):
    for f in env.files.values():
        if isinstance(f, SerializedFile):
            f._m_target_platform = 13
            f.target_platform = BuildTarget.Android
            f.set_version(unity_version)
        if hasattr(f, "files"):
            for sf in f.files.values():
                if isinstance(sf, SerializedFile):
                    sf._m_target_platform = 13
                    sf.target_platform = BuildTarget.Android
                    sf.set_version(unity_version)


def patch_globalgamemanagers(pc_ggm_path, ad_ggm_path, dst_ggm_path):
    pc_env = UnityPy.load(pc_ggm_path)
    ad_env = UnityPy.load(ad_ggm_path)
    unity_version = next(
        (f.unity_version for f in ad_env.files.values() if isinstance(f, SerializedFile) and getattr(f, "unity_version", None)),
        "2020.3.12f1",
    )

    pc_bs_obj = next(o for o in pc_env.objects if o.type.name == "BuildSettings")
    pc_bs_tree = pc_bs_obj.read_typetree()
    pc_bs_tree["m_GraphicsAPIs"] = [11, 21]  # OpenGLES3=11, Vulkan=21
    pc_bs_tree["m_Version"] = unity_version
    pc_bs_obj.save_typetree(pc_bs_tree)

    ad_ps_obj = next(o for o in ad_env.objects if o.type.name == "PlayerSettings")
    merged_ps = ad_ps_obj.read_typetree()
    pc_ps_obj = next(o for o in pc_env.objects if o.type.name == "PlayerSettings")
    pc_ps_tree = pc_ps_obj.read_typetree()

    merged_ps["companyName"] = pc_ps_tree.get("companyName", "IronhideGameStudio")
    merged_ps["productName"] = "Legends of Kingdom Rush"
    merged_ps["bundleVersion"] = pc_ps_tree.get("bundleVersion", "3.1.0")
    merged_ps["qualitySettingsNames"] = pc_ps_tree.get("qualitySettingsNames", ["CustomKRLegends"])
    merged_ps["m_StackTraceTypes"] = pc_ps_tree.get("m_StackTraceTypes", merged_ps["m_StackTraceTypes"])
    merged_ps["m_ActiveColorSpace"] = pc_ps_tree.get("m_ActiveColorSpace", 0)
    merged_ps["m_MTRendering"] = True
    merged_ps["androidStartInFullscreen"] = True
    merged_ps["androidRenderOutsideSafeArea"] = True
    ad_ps_obj.save_typetree(merged_ps)
    pc_ps_obj.set_raw_data(ad_ps_obj.get_raw_data())

    # Replace Hidden/VideoDecodeOSX (16002) with Hidden/VideoDecodeAndroid (16003) in GraphicsSettings
    pc_gs_obj = next(o for o in pc_env.objects if o.type.name == "GraphicsSettings")
    pc_gs_tree = pc_gs_obj.read_typetree()
    always = pc_gs_tree.get("m_AlwaysIncludedShaders", [])
    replaced_vd = False
    for item in always:
        if item.get("m_FileID") == 1 and item.get("m_PathID") == 16002:
            item["m_PathID"] = 16003
            replaced_vd = True
    if not any(x.get("m_FileID") == 1 and x.get("m_PathID") == 16003 for x in always):
        always.append({"m_FileID": 1, "m_PathID": 16003})
    pc_gs_tree["m_AlwaysIncludedShaders"] = always
    pc_gs_obj.save_typetree(pc_gs_tree)
    print(f"Updated GraphicsSettings m_AlwaysIncludedShaders for VideoDecodeAndroid (replaced_osx={replaced_vd})")

    set_android_target(pc_env, unity_version)
    with open(dst_ggm_path, "wb") as f:
        f.write(pc_env.file.save())
    print(f"Patched globalgamemanagers (Unity {unity_version}) -> {dst_ggm_path}")
    return unity_version


def extract_launcher_icon(pc_bundles_dir, project_dir):
    try:
        from PIL import Image
    except ImportError:
        print("Warning: Pillow not installed, skipping launcher icon extraction.")
        return

    images_bundle = os.path.join(pc_bundles_dir, "images")
    if not os.path.isfile(images_bundle):
        print(f"Warning: {images_bundle} not found, keeping default Unity launcher icon.")
        return

    env = UnityPy.load(images_bundle)
    logo_img = None
    for preferred_type in ("Sprite", "Texture2D"):
        for target_name in ("KRRPG_Logo", "Asst_GameLogo_v2"):
            for o in env.objects:
                if o.type.name != preferred_type:
                    continue
                data = o.read()
                if getattr(data, "m_Name", "") == target_name:
                    logo_img = data.image.convert("RGBA")
                    break
            if logo_img is not None:
                break
        if logo_img is not None:
            break

    if logo_img is None:
        print("Warning: KRRPG_Logo not found in images bundle, keeping default Unity icon.")
        return

    bbox = logo_img.getbbox()
    if bbox:
        logo_img = logo_img.crop(bbox)

    res_dir = os.path.join(project_dir, "launcher", "src", "main", "res", "mipmap-mdpi")
    os.makedirs(res_dir, exist_ok=True)
    bg_color = (18, 12, 10, 255)

    def fit_centered(canvas_size, max_dim, bg):
        canvas = Image.new("RGBA", (canvas_size, canvas_size), bg)
        w, h = logo_img.size
        scale = min(max_dim / w, max_dim / h)
        nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
        resized = logo_img.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas.paste(resized, ((canvas_size - nw) // 2, (canvas_size - nh) // 2), resized)
        return canvas

    fit_centered(432, 288, (0, 0, 0, 0)).save(os.path.join(res_dir, "ic_launcher_foreground.png"))
    Image.new("RGBA", (432, 432), bg_color).save(os.path.join(res_dir, "ic_launcher_background.png"))
    fit_centered(192, 164, bg_color).save(os.path.join(res_dir, "app_icon.png"))
    print(f"Generated Android launcher icons from KRRPG_Logo -> {res_dir}")


def patch_scripting_assemblies(pc_sa_path, ad_sa_path, dst_sa_path):
    with open(ad_sa_path, "r", encoding="utf-8") as f:
        ad_sa = json.load(f)
    with open(pc_sa_path, "r", encoding="utf-8") as f:
        pc_sa = json.load(f)

    # Engine modules from Android 2020.3.12f1 (excludes ClusterInput/ClusterRenderer/VirtualTexturing)
    names = []
    types = []
    seen = set()
    for n, t in zip(ad_sa["names"], ad_sa["types"]):
        if t == 2 and n not in seen:
            names.append(n)
            types.append(t)
            seen.add(n)
    # User/script assemblies from PC + Newtonsoft.Json from Android
    for n, t in zip(pc_sa["names"], pc_sa["types"]):
        if t != 2 and n not in seen:
            names.append(n)
            types.append(t)
            seen.add(n)
    for n, t in zip(ad_sa["names"], ad_sa["types"]):
        if n not in seen:
            names.append(n)
            types.append(t)
            seen.add(n)

    with open(dst_sa_path, "w", encoding="utf-8") as f:
        json.dump({"names": names, "types": types}, f, separators=(",", ":"))
    print(f"Wrote ScriptingAssemblies.json ({len(names)} assemblies) -> {dst_sa_path}")


def parse_args():
    parser = argparse.ArgumentParser(description="Convert Legends of Kingdom Rush PC assets & bundles for Android.")
    parser.add_argument("--pc-data", required=True, help="Path to PC game's legends_Data directory")
    parser.add_argument(
        "--export-dir",
        default=os.path.join(REPO_ROOT, "ShaderBuilder", "ExportedGradle"),
        help="Path to Unity ExportedGradle directory",
    )
    parser.add_argument(
        "--project-dir",
        default=os.path.join(REPO_ROOT, "AndroidProject"),
        help="Path to target AndroidProject directory",
    )
    parser.add_argument(
        "--compiled-bundle",
        default=os.path.join(REPO_ROOT, "ShaderBuilder", "CompiledBundles", "compiled_android_shaders"),
        help="Path to compiled_android_shaders AssetBundle",
    )
    parser.add_argument("--ggm-only", action="store_true", help="Only patch globalgamemanagers")
    parser.add_argument("--extract-icon", action="store_true", help="Extract Android launcher icons from PC assets")
    return parser.parse_args()


def main():
    args = parse_args()
    pc_data = os.path.abspath(args.pc_data)
    ad_export_data = os.path.join(os.path.abspath(args.export_dir), "unityLibrary", "src", "main", "assets", "bin", "Data")
    project_dir = os.path.abspath(args.project_dir)
    ad_project_data = os.path.join(project_dir, "unityLibrary", "src", "main", "assets", "bin", "Data")
    compiled_shaders = os.path.abspath(args.compiled_bundle)
    pc_bundles_dir = os.path.join(pc_data, "StreamingAssets", "AssetBundles", "Windows")
    ad_bundles_dir = os.path.join(project_dir, "unityLibrary", "src", "main", "assets", "AssetBundles", "Android")

    for label, p in [("pc-data", pc_data), ("export-dir Data", ad_export_data), ("project-dir Data", ad_project_data)]:
        if not os.path.isdir(p):
            raise FileNotFoundError(f"Missing {label} directory: {p}")

    if args.ggm_only:
        patch_globalgamemanagers(
            os.path.join(pc_data, "globalgamemanagers"),
            os.path.join(ad_export_data, "globalgamemanagers"),
            os.path.join(ad_project_data, "globalgamemanagers"),
        )
        return

    if not os.path.isfile(compiled_shaders):
        raise FileNotFoundError(f"Missing compiled shaders bundle: {compiled_shaders}")

    shader_nodes, android_shaders = collect_android_shaders(compiled_shaders, ad_export_data)
    print(f"Loaded {len(android_shaders)} compiled Android shaders.")

    # 1. Copy untouched PC Data binary blobs (.resS, .resource, RuntimeInitializeOnLoads.json, level*)
    for item in os.listdir(pc_data):
        src = os.path.join(pc_data, item)
        dst = os.path.join(ad_project_data, item)
        if not os.path.isfile(src):
            continue
        if item in ("boot.config", "unity default resources"):
            continue
        if item.endswith((".resS", ".resource")) or item == "RuntimeInitializeOnLoads.json" or item.startswith("level"):
            shutil.copy2(src, dst)
            print(f"Copied {item}")

    # 2. Patch globalgamemanagers & ScriptingAssemblies.json
    unity_version = patch_globalgamemanagers(
        os.path.join(pc_data, "globalgamemanagers"),
        os.path.join(ad_export_data, "globalgamemanagers"),
        os.path.join(ad_project_data, "globalgamemanagers"),
    )
    patch_scripting_assemblies(
        os.path.join(pc_data, "ScriptingAssemblies.json"),
        os.path.join(ad_export_data, "ScriptingAssemblies.json"),
        os.path.join(ad_project_data, "ScriptingAssemblies.json"),
    )

    # 3. Copy & patch .assets files (globalgamemanagers.assets, resources.assets, sharedassets0.assets, level0)
    total_replaced = 0
    all_missing = []
    all_conv = []

    for fname in ["globalgamemanagers.assets", "resources.assets", "sharedassets0.assets", "level0"]:
        src = os.path.join(pc_data, fname)
        dst = os.path.join(ad_project_data, fname)
        if not os.path.exists(src):
            continue
        env = UnityPy.load(src)
        rep, miss = patch_shaders_in_env(env, shader_nodes, android_shaders, fname)
        conv = convert_dxt_textures(env, fname)

        if fname == "resources.assets":
            # Switch activeBuildFlavor store from "steam" -> "android"
            for o in env.objects:
                if o.path_id == 1210 and o.type.name == "TextAsset":
                    ta = o.read()
                    txt = ta.m_Script if isinstance(ta.m_Script, str) else bytes(ta.m_Script).decode("utf-8")
                    if '"steam"' in txt:
                        new_txt = txt.replace('"store" : "steam"', '"store" : "android"')
                        ta.m_Script = new_txt
                        ta.save()
                        print("Patched activeBuildFlavor (resources.assets pid=1210): store='android'")

        set_android_target(env, unity_version)
        with open(dst, "wb") as f:
            f.write(env.file.save())
        total_replaced += rep
        all_missing.extend(miss)
        all_conv.extend(conv)
        print(f"Processed {fname}: shaders_replaced={rep}, dxt_converted={len(conv)}")

    # 4. Copy & patch AssetBundles -> assets/AssetBundles/Android/
    os.makedirs(ad_bundles_dir, exist_ok=True)
    win_manifest = os.path.join(pc_bundles_dir, "Windows")
    if os.path.exists(win_manifest):
        shutil.copy2(win_manifest, os.path.join(ad_bundles_dir, "Android"))
        print("Copied manifest bundle Windows -> Android")

    for item in sorted(os.listdir(pc_bundles_dir)):
        if item in ("Windows", "Windows.manifest", "buildlogtep.json") or item.endswith(".manifest"):
            continue
        src = os.path.join(pc_bundles_dir, item)
        dst = os.path.join(ad_bundles_dir, item)
        if not os.path.isfile(src):
            continue
        env = UnityPy.load(src)
        rep, miss = patch_shaders_in_env(env, shader_nodes, android_shaders, f"bundle:{item}")
        conv = convert_dxt_textures(env, f"bundle:{item}")
        set_android_target(env, unity_version)
        with open(dst, "wb") as f:
            f.write(env.file.save(packer="lz4"))
        total_replaced += rep
        all_missing.extend(miss)
        all_conv.extend(conv)
        print(f"Processed bundle {item}: shaders_replaced={rep}, dxt_converted={len(conv)}")

    if args.extract_icon:
        extract_launcher_icon(pc_bundles_dir, project_dir)

    print(f"\nSummary: total_shaders_replaced={total_replaced}, converted_dxt={all_conv}, missing_shaders={all_missing}")
    if all_missing:
        raise RuntimeError(f"Missing Android shaders: {all_missing}")

    # 5. Post-patch self-verification across ALL output Data + Bundles
    print("\n=== Post-patch verification ===")
    verify_ggm = UnityPy.load(os.path.join(ad_project_data, "globalgamemanagers"))
    bs = next(o for o in verify_ggm.objects if o.type.name == "BuildSettings").read_typetree()
    assert bs["m_GraphicsAPIs"] == [11, 21], f"Bad m_GraphicsAPIs: {bs['m_GraphicsAPIs']}"
    print("Verified globalgamemanagers BuildSettings.m_GraphicsAPIs =", bs["m_GraphicsAPIs"], "version =", bs["m_Version"])

    verify_files = [
        os.path.join(ad_project_data, "globalgamemanagers"),
        os.path.join(ad_project_data, "globalgamemanagers.assets"),
        os.path.join(ad_project_data, "resources.assets"),
        os.path.join(ad_project_data, "sharedassets0.assets"),
        os.path.join(ad_project_data, "level0"),
        os.path.join(ad_project_data, "Resources", "unity_builtin_extra"),
    ] + [os.path.join(ad_bundles_dir, x) for x in os.listdir(ad_bundles_dir) if x != "Android" and os.path.isfile(os.path.join(ad_bundles_dir, x))]

    bad_shaders = []
    bad_textures = []
    bad_targets = []
    checked_shaders = 0
    for vp in verify_files:
        if not os.path.exists(vp):
            continue
        ve = UnityPy.load(vp)
        for f in ve.files.values():
            if isinstance(f, SerializedFile) and f.target_platform != BuildTarget.Android:
                bad_targets.append((os.path.basename(vp), f.name, f.target_platform))
            if hasattr(f, "files"):
                for sf in f.files.values():
                    if isinstance(sf, SerializedFile) and sf.target_platform != BuildTarget.Android:
                        bad_targets.append((os.path.basename(vp), sf.name, sf.target_platform))
        for o in ve.objects:
            if o.type.name == "Shader":
                st = o.read_typetree(nodes=shader_nodes)
                pl = list(st.get("platforms", []))
                nm = st["m_ParsedForm"]["m_Name"]
                blob = st.get("compressedBlob", b"")
                checked_shaders += 1
                if (9 not in pl and 18 not in pl) or len(blob) == 0:
                    bad_shaders.append((os.path.basename(vp), o.path_id, nm, pl, len(blob)))
            elif o.type.name == "Texture2D":
                tx = o.read()
                fmt = int(tx.m_TextureFormat)
                if fmt in (10, 12, 24, 25, 26, 27, 28, 29):
                    bad_textures.append((os.path.basename(vp), o.path_id, tx.m_Name, fmt))
            elif o.path_id == 1210 and os.path.basename(vp) == "resources.assets" and o.type.name == "TextAsset":
                ta = o.read()
                txt = ta.m_Script if isinstance(ta.m_Script, str) else bytes(ta.m_Script).decode("utf-8")
                assert '"store" : "android"' in txt, "activeBuildFlavor not patched!"
    print(f"Verified {checked_shaders} Shaders (bad={bad_shaders}), Textures (bad_dxt={bad_textures}), Targets (bad_targets={bad_targets})")
    assert not bad_targets, f"Non-Android SerializedFiles found: {bad_targets}"
    assert not bad_shaders, f"Bad shaders found: {bad_shaders}"
    assert not bad_textures, f"Bad DXT textures found: {bad_textures}"
    print("ALL ASSETS AND BUNDLES VERIFIED FOR ANDROID CLEANLY!")


if __name__ == "__main__":
    main()
