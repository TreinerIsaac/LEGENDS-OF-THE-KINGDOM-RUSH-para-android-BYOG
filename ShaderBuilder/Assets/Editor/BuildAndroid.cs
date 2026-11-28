using System;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;

public static class BuildAndroid
{
    public static void ExportGradle()
    {
        // Switch to Android if needed
        if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.Android)
        {
            EditorUserBuildSettings.SwitchActiveBuildTarget(BuildTargetGroup.Android, BuildTarget.Android);
        }

        PlayerSettings.SetScriptingBackend(BuildTargetGroup.Android, ScriptingImplementation.Mono2x);
        PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARMv7;
        PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
        PlayerSettings.SetGraphicsAPIs(BuildTarget.Android, new[] { GraphicsDeviceType.OpenGLES3, GraphicsDeviceType.Vulkan });
        PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel22;
        PlayerSettings.Android.targetSdkVersion = (AndroidSdkVersions)30;
        PlayerSettings.defaultInterfaceOrientation = UIOrientation.AutoRotation;
        PlayerSettings.allowedAutorotateToPortrait = false;
        PlayerSettings.allowedAutorotateToPortraitUpsideDown = false;
        PlayerSettings.allowedAutorotateToLandscapeLeft = true;
        PlayerSettings.allowedAutorotateToLandscapeRight = true;
        PlayerSettings.colorSpace = ColorSpace.Gamma;
        PlayerSettings.companyName = "IronhideGameStudio";
        PlayerSettings.productName = "Legends of Kingdom Rush";
        PlayerSettings.SetApplicationIdentifier(BuildTargetGroup.Android, "com.ironhidegames.legends");
        PlayerSettings.stripEngineCode = false;

        EditorUserBuildSettings.exportAsGoogleAndroidProject = true;
        EditorUserBuildSettings.androidBuildSystem = AndroidBuildSystem.Gradle;

        string projectRoot = Directory.GetParent(Application.dataPath).FullName;
        string outDir = Path.Combine(projectRoot, "ExportedGradle");
        if (Directory.Exists(outDir)) Directory.Delete(outDir, true);

        if (!File.Exists("Assets/Main.unity"))
        {
            var scene = UnityEditor.SceneManagement.EditorSceneManager.NewScene(UnityEditor.SceneManagement.NewSceneSetup.DefaultGameObjects, UnityEditor.SceneManagement.NewSceneMode.Single);
            UnityEditor.SceneManagement.EditorSceneManager.SaveScene(scene, "Assets/Main.unity");
        }
        var scenes = new[] { "Assets/Main.unity" };

        var opts = new BuildPlayerOptions
        {
            scenes = scenes,
            locationPathName = outDir,
            target = BuildTarget.Android,
            targetGroup = BuildTargetGroup.Android,
            options = BuildOptions.None
        };

        var report = BuildPipeline.BuildPlayer(opts);
        Debug.Log("Build Result: " + report.summary.result + " errors=" + report.summary.totalErrors);
        if (report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded)
        {
            EditorApplication.Exit(1);
        }
    }

    public static void BuildShadersBundle()
    {
        if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.Android)
        {
            EditorUserBuildSettings.SwitchActiveBuildTarget(BuildTargetGroup.Android, BuildTarget.Android);
        }
        PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
        PlayerSettings.SetGraphicsAPIs(BuildTarget.Android, new[] { GraphicsDeviceType.OpenGLES3, GraphicsDeviceType.Vulkan });

        // Put BuiltinMats inside Resources so ExportGradle keeps all material variants in unity_builtin_extra
        string matDir = "Assets/Resources/BuiltinMats";
        if (Directory.Exists("Assets/GameShaders/BuiltinMats")) Directory.Delete("Assets/GameShaders/BuiltinMats", true);
        if (Directory.Exists(matDir)) Directory.Delete(matDir, true);
        Directory.CreateDirectory(matDir);

        var builtinSpecs = new (string shader, string[] keywords)[]
        {
            ("Standard", new[] { "" }),
            ("Standard", new[] { "_GLOSSYREFLECTIONS_OFF", "_SPECULARHIGHLIGHTS_OFF" }),
            ("Standard", new[] { "_ALPHABLEND_ON" }),
            ("Standard", new[] { "_ALPHATEST_ON" }),
            ("Sprites/Default", new[] { "" }),
            ("Sprites/Default", new[] { "PIXELSNAP_ON" }),
            ("Sprites/Default", new[] { "ETC1_EXTERNAL_ALPHA" }),
            ("Sprites/Mask", new[] { "" }),
            ("UI/Default", new[] { "" }),
            ("UI/Default", new[] { "UNITY_UI_CLIP_RECT" }),
            ("UI/Default", new[] { "UNITY_UI_ALPHACLIP" }),
            ("UI/Default", new[] { "UNITY_UI_CLIP_RECT", "UNITY_UI_ALPHACLIP" }),
            ("UI/Default Font", new[] { "" }),
            ("Hidden/Compositing", new[] { "" }),
            ("Legacy Shaders/Diffuse", new[] { "" }),
            ("Legacy Shaders/VertexLit", new[] { "" }),
            ("Legacy Shaders/Transparent/VertexLit", new[] { "" }),
            ("Legacy Shaders/Particles/Additive", new[] { "" }),
            ("Legacy Shaders/Particles/Alpha Blended", new[] { "" }),
            ("Legacy Shaders/Particles/Alpha Blended Premultiply", new[] { "" }),
            ("Mobile/Particles/Additive", new[] { "" }),
            ("Mobile/Particles/Additive", new[] { "ETC1_EXTERNAL_ALPHA" }),
            ("Mobile/Particles/Alpha Blended", new[] { "" }),
            ("Mobile/Particles/Alpha Blended", new[] { "ETC1_EXTERNAL_ALPHA" }),
            ("Mobile/Particles/Alpha Blended", new[] { "_EMISSION" }),
            ("Mobile/Unlit (Supports Lightmap)", new[] { "" }),
            ("Mobile/Unlit (Supports Lightmap)", new[] { "ETC1_EXTERNAL_ALPHA" }),
            ("Particles/Standard Unlit", new[] { "" }),
            ("Particles/Standard Unlit", new[] { "_ALPHABLEND_ON" }),
            ("Particles/Standard Unlit", new[] { "_ALPHATEST_ON" }),
            ("Unlit/Color", new[] { "" }),
            ("Unlit/Texture", new[] { "" }),
        };

        var assetList = new System.Collections.Generic.List<string>();
        int idx = 0;
        foreach (var spec in builtinSpecs)
        {
            var sh = Shader.Find(spec.shader);
            if (sh == null)
            {
                Debug.LogWarning("Could not find built-in shader: " + spec.shader);
                continue;
            }
            var mat = new Material(sh);
            foreach (var kw in spec.keywords)
                if (!string.IsNullOrEmpty(kw)) mat.EnableKeyword(kw);
            string matPath = $"{matDir}/mat_{idx++:D2}.mat";
            AssetDatabase.CreateAsset(mat, matPath);
            assetList.Add(matPath);
        }
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        string projectRoot = Directory.GetParent(Application.dataPath).FullName;
        string outDir = Path.Combine(projectRoot, "CompiledBundles");
        Directory.CreateDirectory(outDir);

        string[] shaderPaths = AssetDatabase.FindAssets("t:Shader", new[] { "Assets/GameShaders" });
        for (int i = 0; i < shaderPaths.Length; i++)
            assetList.Add(AssetDatabase.GUIDToAssetPath(shaderPaths[i]));

        var assetNames = assetList.ToArray();
        Debug.Log($"Building {shaderPaths.Length} custom/TMP shaders + {idx} builtin mats into Android AssetBundle...");
        var abb = new AssetBundleBuild
        {
            assetBundleName = "compiled_android_shaders",
            assetNames = assetNames
        };
        var manifest = BuildPipeline.BuildAssetBundles(outDir, new[] { abb }, BuildAssetBundleOptions.ChunkBasedCompression, BuildTarget.Android);
        if (manifest == null)
        {
            Debug.LogError("BuildAssetBundles failed!");
            EditorApplication.Exit(1);
        }
        Debug.Log("Built compiled_android_shaders successfully!");
    }
}
