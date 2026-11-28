import argparse
import glob
import os
import tarfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BASE = os.path.join(REPO_ROOT, "ShaderBuilder", "Assets", "GameShaders")


def extract_tmp_shaders(tmp_dir, pkg_path=None):
    """Extract official TextMeshPro shaders from Unity's UPM package and force multi_compile variants."""
    if pkg_path is None:
        patterns = [
            os.path.join(REPO_ROOT, "ShaderBuilder", "Library", "PackageCache", "com.unity.textmeshpro*", "Package Resources", "TMP Essential Resources.unitypackage"),
            os.path.join(REPO_ROOT, "ShaderBuilder", "Library", "PackageCache", "com.unity.textmeshpro*", "Package Resources", "*Essential*.unitypackage"),
        ]
        for pat in patterns:
            matches = sorted(glob.glob(pat))
            if matches:
                pkg_path = matches[-1]
                break
        if pkg_path is None:
            raise FileNotFoundError(
                "Could not find 'TMP Essential Resources.unitypackage' under ShaderBuilder/Library/PackageCache. "
                "Run Unity batchmode once on ShaderBuilder first so UPM restores com.unity.textmeshpro."
            )

    os.makedirs(tmp_dir, exist_ok=True)
    buckets = {}
    with tarfile.open(pkg_path, "r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = member.name.replace("\\", "/").split("/", 1)
            if len(parts) != 2:
                continue
            guid, kind = parts
            if kind in ("pathname", "asset"):
                buckets.setdefault(guid, {})[kind] = tf.extractfile(member).read()

    extracted = 0
    for item in buckets.values():
        if "pathname" not in item or "asset" not in item:
            continue
        asset_path = item["pathname"].decode("utf-8", errors="replace").splitlines()[0].strip()
        if not asset_path.startswith("Assets/TextMesh Pro/Shaders/"):
            continue
        fname = os.path.basename(asset_path)
        if not fname.endswith((".shader", ".cginc")):
            continue
        text = item["asset"].decode("utf-8", errors="replace")
        # Convert shader_feature -> multi_compile so all TMPro variants compile into the Android bundle
        text = text.replace("#pragma shader_feature_local", "#pragma multi_compile_local")
        text = text.replace("#pragma shader_feature", "#pragma multi_compile")
        with open(os.path.join(tmp_dir, fname), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        extracted += 1

    if extracted == 0:
        raise RuntimeError(f"No TMP shader files extracted from {pkg_path}")
    print(f"Extracted {extracted} TMP shaders from {os.path.basename(pkg_path)} -> {tmp_dir}")
    return extracted


def _parse_args():
    parser = argparse.ArgumentParser(description="Generate Android shaders and extract TMPro shaders from UPM.")
    parser.add_argument("--shader-dir", default=DEFAULT_BASE, help="Target Assets/GameShaders directory")
    parser.add_argument("--tmp-pkg", default=None, help="Optional explicit path to TMP Essential Resources.unitypackage")
    parser.add_argument("--tmp-only", action="store_true", help="Only extract TMPro shaders and exit")
    return parser.parse_args()


_ARGS = _parse_args()
BASE = os.path.abspath(_ARGS.shader_dir)
TMP_DIR = os.path.join(BASE, "TMP")
CUSTOM_DIR = os.path.join(BASE, "Custom")
UIEFFECT_DIR = os.path.join(BASE, "UIEffect")
TMP_FIXED_DIR = os.path.join(BASE, "TMP_Fixed")
for d in (TMP_DIR, CUSTOM_DIR, UIEFFECT_DIR, TMP_FIXED_DIR):
    os.makedirs(d, exist_ok=True)

extract_tmp_shaders(TMP_DIR, _ARGS.tmp_pkg)
if _ARGS.tmp_only:
    raise SystemExit(0)

def w(folder, fname, content):
    p = os.path.join(folder, fname)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(content.lstrip("\n"))

# ==============================================================================
# 1. CUSTOM / THIRD-PARTY SHADERS
# ==============================================================================

w(CUSTOM_DIR, "2DxFX_Standard_GrayScale.shader", r'''
Shader "2DxFX/Standard/GrayScale"
{
    Properties
    {
        _MainTex ("Base (RGB)", 2D) = "white" {}
        _Alpha ("Alpha", Range(0, 1)) = 1.0
        _Color ("_Color", Color) = (1,1,1,1)
        _Tint ("_Tint", Color) = (1,1,1,1)
        _EffectAmount ("Effect Amount", Range(0, 1)) = 1.0
    }
    SubShader
    {
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex   : POSITION;
                float4 color    : COLOR;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float2 texcoord  : TEXCOORD0;
                float4 vertex    : SV_POSITION;
                fixed4 color     : COLOR;
            };

            sampler2D _MainTex;
            float _EffectAmount;
            float _Alpha;
            fixed4 _Color;
            fixed4 _Tint;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.texcoord = IN.texcoord;
                OUT.vertex = UnityObjectToClipPos(IN.vertex);
                OUT.color = IN.color;
                return OUT;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 tex = tex2D(_MainTex, i.texcoord);
                fixed3 rgb = tex.rgb * i.color.rgb;
                float lum = dot(rgb, _Color.rgb);
                fixed3 finalRgb = lerp(rgb, float3(lum, lum, lum), _EffectAmount) * _Tint.rgb;
                float finalAlpha = tex.a * i.color.a - _Alpha;
                return fixed4(finalRgb, finalAlpha);
            }
            ENDCG
        }
    }
    Fallback "Sprites/Default"
}
''')

w(CUSTOM_DIR, "Custom_Mobile_UnlitColor.shader", r'''
Shader "Custom/Mobile/UnlitColor"
{
    Properties
    {
        _MainTex ("Base (RGB)", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
    }
    SubShader
    {
        LOD 100
        Tags { "RenderType"="Opaque" }
        Pass
        {
            Tags { "LIGHTMODE"="Vertex" "RenderType"="Opaque" }
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                fixed4 color : COLOR0;
                float2 uv : TEXCOORD0;
                float4 vertex : SV_POSITION;
            };

            sampler2D _MainTex;
            float4 _MainTex_ST;
            fixed4 _Color;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.color = fixed4(0, 0, 0, 1);
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                o.vertex = UnityObjectToClipPos(v.vertex);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                return tex2D(_MainTex, i.uv) * _Color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Custom_Vignette.shader", r'''
Shader "Custom/Vignette"
{
    Properties
    {
        _MainTex ("Base (RGB)", 2D) = "white" {}
        _VignettePower ("VignettePower", Range(0, 6)) = 5.5
    }
    SubShader
    {
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float4 vertex : SV_POSITION;
                float2 uv : TEXCOORD0;
            };

            sampler2D _MainTex;
            float _VignettePower;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.uv = v.texcoord;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float2 dist = (i.uv - 0.5) * 1.25;
                float v = 1.0 - dot(dist, dist) * _VignettePower;
                return tex2D(_MainTex, i.uv) * v;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "ExoSkeleton_Default.shader", r'''
Shader "ExoSkeleton/Default"
{
    Properties
    {
        _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha
            ZTest Less
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float4 color : COLOR;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                float2 uv : TEXCOORD0;
            };

            sampler2D _MainTex;
            fixed4 _Color;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.uv = v.texcoord;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                return tex2D(_MainTex, i.uv) * i.color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "ExoSkeleton_DefaultTinted.shader", r'''
Shader "ExoSkeleton/DefaultTinted"
{
    Properties
    {
        _MainTex ("Sprite Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha
            ZTest Less
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float4 color : COLOR;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                float2 uv : TEXCOORD0;
            };

            sampler2D _MainTex;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color;
                o.uv = v.texcoord;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 c = tex2D(_MainTex, i.uv);
                return fixed4(i.color.rgb, c.a * i.color.a);
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Grayscale.shader", r'''
Shader "Grayscale"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        _GrayscaleAmount ("Grayscale Amount", Range(0, 1)) = 1.0
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Stencil
        {
            Ref [_Stencil]
            Comp [_StencilComp]
            Pass [_StencilOp]
            ReadMask [_StencilReadMask]
            WriteMask [_StencilWriteMask]
        }
        Cull Off
        Lighting Off
        ZWrite Off
        ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float4 color : COLOR;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                float2 texcoord : TEXCOORD0;
                float4 worldPosition : TEXCOORD1;
            };

            sampler2D _MainTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;
            float _GrayscaleAmount;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.worldPosition = v.vertex;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.texcoord = v.texcoord;
                o.color = v.color * _Color;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 c = (tex2D(_MainTex, i.texcoord) + _TextureSampleAdd) * i.color;
                c.a *= UnityGet2DClipping(i.worldPosition.xy, _ClipRect);
                #ifdef UNITY_UI_ALPHACLIP
                clip(c.a - 0.001);
                #endif
                float lum = dot(c.rgb, float3(0.3, 0.59, 0.11));
                c.rgb = lerp(c.rgb, float3(lum, lum, lum), _GrayscaleAmount);
                return c;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Hidden_ColorMaskShader.shader", r'''
Shader "Hidden/ColorMaskShader"
{
    Properties
    {
        _MainTex ("", 2D) = "white" {}
        _Cutoff ("", Float) = 0.5
        _COLORMASK_Color ("", Color) = (1,1,1,1)
    }
    SubShader
    {
        Tags { "IgnoreProjector"="True" "Queue"="Geometry" "RenderType"="Opaque" }
        Pass
        {
            ColorMask RGB
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ PIXELSNAP_ON
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float3 normal : NORMAL; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; float2 uv : TEXCOORD0; };
            fixed4 _COLORMASK_Color;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                #ifdef PIXELSNAP_ON
                o.vertex = UnityPixelSnap(o.vertex);
                #endif
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target { return _COLORMASK_Color; }
            ENDCG
        }
    }
    SubShader
    {
        Tags { "IgnoreProjector"="True" "Queue"="AlphaTest" "RenderType"="TransparentCutout" }
        Pass
        {
            ColorMask RGB
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ PIXELSNAP_ON
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float3 normal : NORMAL; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; float2 uv : TEXCOORD0; };
            sampler2D _MainTex;
            float _Cutoff;
            fixed4 _COLORMASK_Color;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                #ifdef PIXELSNAP_ON
                o.vertex = UnityPixelSnap(o.vertex);
                #endif
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target {
                fixed4 c = tex2D(_MainTex, i.uv);
                clip(c.a - _Cutoff);
                return _COLORMASK_Color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Hidden_ColorMaskShaderAlpha.shader", r'''
Shader "Hidden/ColorMaskShaderAlpha"
{
    Properties
    {
        _MainTex ("", 2D) = "white" {}
        _Cutoff ("", Float) = 0.5
        _COLORMASK_Color ("", Color) = (1,1,1,1)
    }
    SubShader
    {
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha
            ZWrite Off
            Cull Off
            ColorMask RGB

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ PIXELSNAP_ON
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float3 normal : NORMAL; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; float2 uv : TEXCOORD0; };
            sampler2D _MainTex;
            fixed4 _COLORMASK_Color;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                #ifdef PIXELSNAP_ON
                o.vertex = UnityPixelSnap(o.vertex);
                #endif
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target {
                fixed4 c = tex2D(_MainTex, i.uv);
                return fixed4(_COLORMASK_Color.rgb, c.a);
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Hidden_OutlineBufferEffect.shader", r'''
Shader "Hidden/OutlineBufferEffect"
{
    Properties
    {
        _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        [MaterialToggle] PixelSnap ("Pixel snap", Float) = 0
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Cull Off
        ZWrite Off
        Blend One OneMinusSrcAlpha

        CGPROGRAM
        #pragma surface surf Lambert vertex:vert keepalpha
        #pragma multi_compile _ PIXELSNAP_ON

        sampler2D _MainTex;
        fixed4 _Color;

        struct Input {
            float2 uv_MainTex;
            fixed4 color;
        };

        void vert(inout appdata_full v, out Input o)
        {
            UNITY_INITIALIZE_OUTPUT(Input, o);
            o.color = v.color;
            #ifdef PIXELSNAP_ON
            v.vertex = UnityPixelSnap(v.vertex);
            #endif
        }

        void surf(Input IN, inout SurfaceOutput o)
        {
            fixed4 c = tex2D(_MainTex, IN.uv_MainTex);
            float a = c.a * IN.color.a * 100000000.0;
            o.Albedo = _Color.rgb * a;
            o.Alpha = a;
        }
        ENDCG
    }
    Fallback "Transparent/VertexLit"
}
''')

w(CUSTOM_DIR, "Hidden_OutlineEffect.shader", r'''
Shader "Hidden/OutlineEffect"
{
    Properties
    {
        _MainTex ("Base (RGB)", 2D) = "white" {}
        _LineColor ("Line Color", Color) = (1,1,1,0.5)
    }
    SubShader
    {
        Pass
        {
            ZTest Always
            ZWrite Off
            Cull Off
            LOD 200
            Tags { "RenderType"="Opaque" }

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float4 vertex : SV_POSITION;
                float2 uv : TEXCOORD0;
            };

            sampler2D _MainTex;
            sampler2D _OutlineSource;
            float _LineThicknessX;
            float _LineThicknessY;
            float _LineIntensity;
            half4 _LineColor1;
            half4 _LineColor2;
            half4 _LineColor3;
            int _FlipY;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.uv = v.texcoord;
                return o;
            }

            half4 frag(v2f i) : SV_Target
            {
                half4 originalPixel = tex2D(_MainTex, i.uv);
                float2 uv = i.uv;
                if (_FlipY == 1)
                    uv.y = 1.0 - uv.y;

                half4 s1 = tex2D(_OutlineSource, uv + float2(_LineThicknessX, 0));
                half4 s2 = tex2D(_OutlineSource, uv - float2(_LineThicknessX, 0));
                half4 s3 = tex2D(_OutlineSource, uv + float2(0, _LineThicknessY));
                half4 s4 = tex2D(_OutlineSource, uv - float2(0, _LineThicknessY));
                half4 center = tex2D(_OutlineSource, uv);

                bool hasR = (s1.r > 0.95) || (s2.r > 0.95) || (s3.r > 0.95) || (s4.r > 0.95);
                bool hasG = (s1.g > 0.95) || (s2.g > 0.95) || (s3.g > 0.95) || (s4.g > 0.95);
                bool hasB = (s1.b > 0.95) || (s2.b > 0.95) || (s3.b > 0.95) || (s4.b > 0.95);

                half4 outline = half4(0, 0, 0, 0);
                if (center.a < 0.95)
                {
                    if (hasR) outline = _LineColor1 * _LineIntensity;
                    else if (hasG) outline = _LineColor2 * _LineIntensity;
                    else if (hasB) outline = _LineColor3 * _LineIntensity;
                }
                return originalPixel + outline;
            }
            ENDCG
        }
    }
    Fallback "Diffuse"
}
''')

w(CUSTOM_DIR, "Hidden_PlainColorOutline.shader", r'''
Shader "Hidden/PlainColorOutline"
{
    Properties
    {
        _MainTex ("Base (RGB)", 2D) = "white" {}
        _OutLineSpread ("Outline Spread", Range(0, 0.01)) = 0.007
        _Color ("Tint", Color) = (1,1,1,1)
        _ColorX ("Tint", Color) = (1,1,1,1)
        _Alpha ("Alpha", Range(0, 1)) = 1.0
    }
    SubShader
    {
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float4 color : COLOR;
                float2 texcoord : TEXCOORD0;
            };
            struct v2f {
                float2 uv : TEXCOORD0;
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
            };

            sampler2D _MainTex;
            float _OutLineSpread;
            fixed4 _Color;
            fixed4 _ColorX;
            float _Alpha;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.uv = v.texcoord;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float s = _OutLineSpread;
                float a = 0;
                a += tex2D(_MainTex, i.uv + float2(-s, s)).a;
                a += tex2D(_MainTex, i.uv + float2(s, -s)).a;
                a += tex2D(_MainTex, i.uv + float2(s, s)).a;
                a += tex2D(_MainTex, i.uv - float2(s, s)).a;
                fixed4 outCol;
                outCol.rgb = _ColorX.rgb * i.color.a;
                outCol.a = (a > 0 ? _Alpha : a) * i.color.a;
                return outCol;
            }
            ENDCG
        }
    }
    Fallback "Sprites/Default"
}
''')

w(CUSTOM_DIR, "IronMarines_TeleportShader.shader", r'''
Shader "IronMarines/TeleportShader"
{
    Properties
    {
        _MainTex ("Base (RGB) Trans (A)", 2D) = "white" {}
        _Color ("Color", Color) = (1,1,1,1)
    }
    SubShader
    {
        LOD 110
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            ZTest Always
            ZWrite Off
            Cull Off
            Blend SrcAlpha One

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };
            sampler2D _MainTex;
            fixed4 _Color;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color;
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target {
                fixed4 c = tex2D(_MainTex, i.uv);
                return fixed4(_Color.rgb, c.a * i.color.a);
            }
            ENDCG
        }
    }
    SubShader
    {
        LOD 100
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            ZWrite Off
            Cull Off
            Blend SrcAlpha OneMinusSrcAlpha

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 vertex : SV_POSITION; };
            sampler2D _MainTex;
            float4 _MainTex_ST;
            v2f vert(appdata_t v) {
                v2f o;
                o.color = saturate(v.color);
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                o.vertex = UnityObjectToClipPos(v.vertex);
                return o;
            }
            fixed4 frag(v2f i) : SV_Target {
                return tex2D(_MainTex, i.uv) * i.color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "IronMarines_UIFlashShader.shader", r'''
Shader "IronMarines/UIFlashShader"
{
    Properties
    {
        _MainTex ("Base (RGB) Trans (A)", 2D) = "white" {}
        _Color ("Color", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
    }
    SubShader
    {
        LOD 110
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Stencil
        {
            Ref [_Stencil]
            Comp [_StencilComp]
            Pass [_StencilOp]
            ReadMask [_StencilReadMask]
            WriteMask [_StencilWriteMask]
        }
        ColorMask [_ColorMask]
        Pass
        {
            ZTest Always
            ZWrite Off
            Cull Off
            Blend SrcAlpha One

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };
            sampler2D _MainTex;
            fixed4 _Color;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color;
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target {
                fixed4 c = tex2D(_MainTex, i.uv);
                return fixed4(_Color.rgb, c.a * i.color.a);
            }
            ENDCG
        }
    }
    SubShader
    {
        LOD 100
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            ZWrite Off
            Cull Off
            Blend SrcAlpha OneMinusSrcAlpha

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 vertex : SV_POSITION; };
            sampler2D _MainTex;
            float4 _MainTex_ST;
            v2f vert(appdata_t v) {
                v2f o;
                o.color = saturate(v.color);
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                o.vertex = UnityObjectToClipPos(v.vertex);
                return o;
            }
            fixed4 frag(v2f i) : SV_Target {
                return tex2D(_MainTex, i.uv) * i.color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Ironhide_SpriteWithAlphaMultiply.shader", r'''
Shader "Ironhide/SpriteWithAlphaMultiply"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _AlphaMultiply ("AlphaMultiply", Float) = 1.0
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend SrcAlpha OneMinusSrcAlpha
            ZTest Less
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };

            sampler2D _MainTex;
            fixed4 _Color;
            float _AlphaMultiply;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.color.a *= _AlphaMultiply;
                o.uv = v.texcoord;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                return tex2D(_MainTex, i.uv) * i.color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Ironhide_ZBlockers.shader", r'''
Shader "Ironhide/ZBlockers"
{
    Properties
    {
        _Color ("Main Color", Color) = (1,1,1,1)
    }
    SubShader
    {
        LOD 100
        Tags { "Queue"="Geometry+1" "RenderType"="Opaque" }
        Pass
        {
            ColorMask 0
            ZWrite On
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; fixed4 color : COLOR; };
            struct v2f { fixed4 color : COLOR; float4 vertex : SV_POSITION; };
            v2f vert(appdata_t v) {
                v2f o;
                o.color = saturate(v.color);
                o.vertex = UnityObjectToClipPos(v.vertex);
                return o;
            }
            fixed4 frag(v2f i) : SV_Target { return i.color; }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Sector12_SpriteSkewShader.shader", r'''
Shader "Sector12/SpriteSkewShader"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        [MaterialToggle] PixelSnap ("Pixel snap", Float) = 0
        _HorizontalSkew ("Horizontal Skew", Float) = 0
        _VerticalSkew ("Vertical Skew", Float) = 0
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            Blend One OneMinusSrcAlpha
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile DUMMY PIXELSNAP_ON
            #include "UnityCG.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };

            sampler2D _MainTex;
            fixed4 _Color;
            float _HorizontalSkew;
            float _VerticalSkew;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                float4 skewed = IN.vertex;
                skewed.x = IN.vertex.x + IN.vertex.y * _HorizontalSkew;
                skewed.y = IN.vertex.y + IN.vertex.x * _VerticalSkew;
                OUT.vertex = UnityObjectToClipPos(skewed);
                #ifdef PIXELSNAP_ON
                OUT.vertex = UnityPixelSnap(OUT.vertex);
                #endif
                OUT.color = IN.color * _Color;
                OUT.uv = IN.texcoord;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                fixed4 c = tex2D(_MainTex, IN.uv) * IN.color;
                c.rgb *= c.a;
                return c;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "Sprites_Opaque.shader", r'''
Shader "Sprites/Opaque"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        [MaterialToggle] PixelSnap ("Pixel snap", Float) = 0
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Geometry" "RenderType"="Opaque" }
        Pass
        {
            ZWrite On
            Cull Back
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile DUMMY PIXELSNAP_ON
            #include "UnityCG.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };

            sampler2D _MainTex;
            fixed4 _Color;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.vertex = UnityObjectToClipPos(IN.vertex);
                #ifdef PIXELSNAP_ON
                OUT.vertex = UnityPixelSnap(OUT.vertex);
                #endif
                OUT.color = IN.color * _Color;
                OUT.uv = IN.texcoord;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                return tex2D(_MainTex, IN.uv) * IN.color;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "UI_Additive.shader", r'''
Shader "UI/Additive"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        _ClipRect ("Clip Rect", Vector) = (-32767,-32767,32767,32767)
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Stencil
        {
            Ref [_Stencil]
            Comp [_StencilComp]
            Pass [_StencilOp]
            ReadMask [_StencilReadMask]
            WriteMask [_StencilWriteMask]
        }
        Cull Off
        Lighting Off
        ZWrite Off
        ZTest [unity_GUIZTestMode]
        Blend One One
        ColorMask [_ColorMask]

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 worldPosition : TEXCOORD1; };

            sampler2D _MainTex;
            float4 _MainTex_ST;
            fixed4 _Color;
            float4 _ClipRect;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.worldPosition = v.vertex;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 c = tex2D(_MainTex, i.uv) * i.color;
                c.a *= UnityGet2DClipping(i.worldPosition.xy, _ClipRect);
                c.rgb *= c.a;
                return c;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "UI_Hole.shader", r'''
Shader "UI/Hole"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        _CenterPosition ("CenterPosition", Vector) = (0,0,0,0)
        _HoleRadius ("Hole Radius", Float) = 100
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Stencil
        {
            Ref [_Stencil]
            Comp [_StencilComp]
            Pass [_StencilOp]
            ReadMask [_StencilReadMask]
            WriteMask [_StencilWriteMask]
        }
        Cull Off
        Lighting Off
        ZWrite Off
        ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile_local __ UNITY_UI_CLIP_RECT
            #pragma multi_compile_local __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 worldPosition : TEXCOORD1; };

            sampler2D _MainTex;
            float4 _MainTex_ST;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;
            float4 _CenterPosition;
            float _HoleRadius;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.worldPosition = v.vertex;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 c = (tex2D(_MainTex, i.uv) + _TextureSampleAdd) * i.color;
                #ifdef UNITY_UI_CLIP_RECT
                c.a *= UnityGet2DClipping(i.worldPosition.xy, _ClipRect);
                #endif
                #ifdef UNITY_UI_ALPHACLIP
                clip(c.a - 0.001);
                #endif
                float2 screenPos = i.vertex.xy;
                #if !defined(UNITY_UV_STARTS_AT_TOP)
                screenPos.y = _ScreenParams.y - screenPos.y;
                #endif
                if (length(screenPos - _CenterPosition.xy) < _HoleRadius)
                    c.a = 0;
                return c;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "UI_HoleSoft.shader", r'''
Shader "UI/HoleSoft"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _ColorMask ("Color Mask", Float) = 15
        _CenterPosition ("CenterPosition", Vector) = (0,0,0,0)
        _HoleRadiusInside ("Hole Radius Inside", Float) = 100
        _HoleRadiusOutside ("Hole Radius Outside", Float) = 100
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Cull Off
        Lighting Off
        ZWrite Off
        Blend One OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ PIXELSNAP_ON
            #pragma multi_compile _ ETC1_EXTERNAL_ALPHA
            #include "UnityCG.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 worldPosition : TEXCOORD1; };

            sampler2D _MainTex;
            sampler2D _AlphaTex;
            float4 _MainTex_ST;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _CenterPosition;
            float _HoleRadiusInside;
            float _HoleRadiusOutside;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.worldPosition = v.vertex;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 c = tex2D(_MainTex, i.uv);
                #ifdef ETC1_EXTERNAL_ALPHA
                c.a = tex2D(_AlphaTex, i.uv).r;
                #endif
                c = (c + _TextureSampleAdd) * i.color;

                float2 screenPos = i.vertex.xy;
                #if !defined(UNITY_UV_STARTS_AT_TOP)
                screenPos.y = _ScreenParams.y - screenPos.y;
                #endif
                float dist = length(screenPos - _CenterPosition.xy);
                if (dist < _HoleRadiusInside)
                    c.a = 0;
                else if (dist < _HoleRadiusOutside)
                    c.a *= (dist - _HoleRadiusInside) / max(0.0001, _HoleRadiusOutside - _HoleRadiusInside);
                return c;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "UI_Particles_Hidden.shader", r'''
Shader "UI/Particles/Hidden"
{
    SubShader
    {
        LOD 100
        Tags { "Queue"="Geometry" "RenderType"="Opaque" }
        Pass
        {
            ZWrite Off
            Cull Off
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            float4 vert() : SV_POSITION { return float4(0,0,0,0); }
            fixed4 frag() : SV_Target { discard; return fixed4(0,0,0,0); }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "UI_ShinyCustom.shader", r'''
Shader "UI/ShinyCustom"
{
    Properties
    {
        [PerRendererData] _MainTex ("Sprite Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        _GrayscaleAmount ("Grayscale Amount", Range(0, 1)) = 1.0
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
    }
    SubShader
    {
        Tags { "CanUseSpriteAtlas"="True" "IgnoreProjector"="True" "PreviewType"="Plane" "Queue"="Transparent" "RenderType"="Transparent" }
        Stencil
        {
            Ref [_Stencil]
            Comp [_StencilComp]
            Pass [_StencilOp]
            ReadMask [_StencilReadMask]
            WriteMask [_StencilWriteMask]
        }
        Cull Off
        Lighting Off
        ZWrite Off
        ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 worldPosition : TEXCOORD1; };

            sampler2D _MainTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t v)
            {
                v2f o;
                o.worldPosition = v.vertex;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color * _Color;
                o.uv = v.texcoord;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 c = (tex2D(_MainTex, i.uv) + _TextureSampleAdd) * i.color;
                c.a *= UnityGet2DClipping(i.worldPosition.xy, _ClipRect);
                #ifdef UNITY_UI_ALPHACLIP
                clip(c.a - 0.001);
                #endif
                return c;
            }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "tk2d_BlendVertexColor.shader", r'''
Shader "tk2d/BlendVertexColor"
{
    Properties
    {
        _MainTex ("Base (RGB) Trans (A)", 2D) = "white" {}
    }
    SubShader
    {
        LOD 110
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            ZTest Always
            ZWrite Off
            Cull Off
            Blend SrcAlpha OneMinusSrcAlpha
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };
            sampler2D _MainTex;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color;
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target { return tex2D(_MainTex, i.uv) * i.color; }
            ENDCG
        }
    }
    SubShader
    {
        LOD 100
        Tags { "IgnoreProjector"="True" "Queue"="Transparent" "RenderType"="Transparent" }
        Pass
        {
            ZWrite Off
            Cull Off
            Blend SrcAlpha OneMinusSrcAlpha
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 vertex : SV_POSITION; };
            sampler2D _MainTex;
            float4 _MainTex_ST;
            v2f vert(appdata_t v) {
                v2f o;
                o.color = saturate(v.color);
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                o.vertex = UnityObjectToClipPos(v.vertex);
                return o;
            }
            fixed4 frag(v2f i) : SV_Target { return tex2D(_MainTex, i.uv) * i.color; }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "tk2d_SolidVertexColor.shader", r'''
Shader "tk2d/SolidVertexColor"
{
    Properties
    {
        _MainTex ("Base (RGB) Trans (A)", 2D) = "white" {}
    }
    SubShader
    {
        LOD 110
        Tags { "IgnoreProjector"="True" "RenderType"="Opaque" }
        Pass
        {
            ZWrite Off
            Cull Off
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { float4 vertex : SV_POSITION; fixed4 color : COLOR; float2 uv : TEXCOORD0; };
            sampler2D _MainTex;
            v2f vert(appdata_t v) {
                v2f o;
                o.vertex = UnityObjectToClipPos(v.vertex);
                o.color = v.color;
                o.uv = v.texcoord;
                return o;
            }
            fixed4 frag(v2f i) : SV_Target { return tex2D(_MainTex, i.uv) * i.color; }
            ENDCG
        }
    }
    SubShader
    {
        LOD 100
        Tags { "IgnoreProjector"="True" "RenderType"="Opaque" }
        Pass
        {
            ZWrite On
            Cull Off
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"
            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f { fixed4 color : COLOR; float2 uv : TEXCOORD0; float4 vertex : SV_POSITION; };
            sampler2D _MainTex;
            float4 _MainTex_ST;
            v2f vert(appdata_t v) {
                v2f o;
                o.color = saturate(v.color);
                o.uv = TRANSFORM_TEX(v.texcoord, _MainTex);
                o.vertex = UnityObjectToClipPos(v.vertex);
                return o;
            }
            fixed4 frag(v2f i) : SV_Target { return tex2D(_MainTex, i.uv) * i.color; }
            ENDCG
        }
    }
}
''')

w(CUSTOM_DIR, "LightningBoltShaderMesh.shader", r'''
Shader "Custom/LightningBoltShaderMesh"
{
    Properties
    {
        _MainTex ("Main Texture (RGBA)", 2D) = "white" {}
        _TintColor ("Tint Color (RGB)", Color) = (1,1,1,1)
        _InvFade ("Soft Particles Factor", Range(0.01, 100)) = 1.0
        _JitterMultiplier ("Jitter Multiplier (Float)", Float) = 0.0
        _Turbulence ("Turbulence (Float)", Float) = 0.0
        _TurbulenceVelocity ("Turbulence Velocity (Vector)", Vector) = (0,0,0,0)
        _SrcBlendMode ("SrcBlendMode (Source Blend Mode)", Float) = 5.0
        _DstBlendMode ("DstBlendMode (Destination Blend Mode)", Float) = 1.0
    }
    SubShader
    {
        Tags { "Queue"="Transparent" }
        Pass
        {
            Name "GlowPass"
            LOD 400
            Blend [_SrcBlendMode] [_DstBlendMode]
            ZWrite Off
            Cull Off

            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ SOFTPARTICLES_ON
            #pragma multi_compile __ INTENSITY_FLICKER
            #pragma multi_compile __ ORTHOGRAPHIC_XZ
            #pragma multi_compile __ ORTHOGRAPHIC_XY
            #pragma multi_compile __ PERSPECTIVE
            #include "UnityCG.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float4 dir : TANGENT;
                float4 color : COLOR;
                float3 dir2 : NORMAL;
                float4 texcoord : TEXCOORD0;
                float4 fadeLifetime : TEXCOORD1;
            };
            struct v2f {
                float2 texcoord : TEXCOORD0;
                fixed4 color : COLOR0;
                float4 pos : SV_POSITION;
                #if defined(SOFTPARTICLES_ON)
                float4 projPos : TEXCOORD1;
                #endif
            };

            sampler2D _MainTex;
            fixed4 _TintColor;
            float _JitterMultiplier;
            float _Turbulence;
            float4 _TurbulenceVelocity;
            float4 _LightningTime;
            float4 _IntensityFlicker;
            sampler2D _IntensityFlickerTexture;
            float _InvFade;
            UNITY_DECLARE_DEPTH_TEXTURE(_CameraDepthTexture);

            inline float rand(float3 pos)
            {
                return frac(sin(dot(pos * _LightningTime.xyz, float3(12.9898, 78.233, 45.5432))) * 43758.5453);
            }

            inline fixed4 lerpColor(float4 c, float3 vertColor, float alpha)
            {
                fixed lerpVal = saturate(
                    step(_LightningTime.y, c.y) * saturate((_LightningTime.y - c.x) / max(0.00001, c.z - c.x)) +
                    step(c.y, _LightningTime.y) * (1.0 - saturate((_LightningTime.y - c.z) / max(0.00001, c.w - c.z)))
                );
                #if defined(INTENSITY_FLICKER)
                fixed2 flickerUV = fixed2(_LightningTime.y * _IntensityFlicker.z + c.x, c.x);
                fixed flicker = tex2Dlod(_IntensityFlickerTexture, float4(flickerUV, 0, 0)).a + _IntensityFlicker.w;
                lerpVal *= (_IntensityFlicker.x + flicker * (_IntensityFlicker.y - _IntensityFlicker.x));
                lerpVal = saturate(lerpVal);
                #endif
                fixed4 col = lerpVal * _TintColor * fixed4(vertColor, 1.0);
                col.a *= alpha;
                return col;
            }

            v2f vert(appdata_t v)
            {
                v2f o;
                o.texcoord = v.texcoord.xy;
                o.color = lerpColor(v.fadeLifetime, v.color.rgb, v.texcoord.w);

                float elapsed = (_LightningTime.y - v.fadeLifetime.x) / max(0.00001, v.fadeLifetime.w - v.fadeLifetime.x);
                float turbidity = _Turbulence / max(0.5, abs(v.dir.w));
                float radius = (v.texcoord.x - 0.5) * 2.0 * v.texcoord.z * 2.0 * abs(v.dir.w);
                float lineWidth = abs(v.dir.w) * 2.0 * v.texcoord.z;
                float jitter = 1.0 + rand(v.vertex.xyz) * _JitterMultiplier * 0.05;
                float dirSign = v.dir.w / abs(v.dir.w);

                float3 worldPos = v.vertex.xyz;

                #if defined(PERSPECTIVE)
                float3 turbulence = ((normalize(v.dir.xyz) * turbidity) + _TurbulenceVelocity.xyz) * elapsed;
                float3 viewDir = normalize(_WorldSpaceCameraPos - v.vertex.xyz);
                float3 n2 = normalize(v.dir2.xyz);
                float3 side = cross(viewDir, n2) * lineWidth * dirSign;
                float3 endCap = n2 * (radius * 1.5);
                worldPos += endCap + side * jitter + turbulence;
                #elif defined(ORTHOGRAPHIC_XY)
                float2 turbulence = ((normalize(v.dir.xy) * turbidity) + _TurbulenceVelocity.xy) * elapsed;
                float2 n2 = normalize(v.dir2.xy);
                float2 perp = normalize(float2(-v.dir2.y, v.dir2.x)) * lineWidth * dirSign;
                float2 endCap = n2 * ((v.texcoord.x - 0.5) * 2.0 * lineWidth * 1.5);
                worldPos.xy += endCap + perp * jitter + turbulence;
                #else
                // default ORTHOGRAPHIC_XZ
                float2 turbulence = ((normalize(v.dir.xz) * turbidity) + _TurbulenceVelocity.xz) * elapsed;
                float2 n2 = normalize(v.dir2.xz);
                float2 perp = normalize(float2(-v.dir2.z, v.dir2.x)) * lineWidth * dirSign;
                float2 endCap = n2 * ((v.texcoord.x - 0.5) * 2.0 * lineWidth * 1.5);
                worldPos.xz += endCap + perp * jitter + turbulence;
                #endif

                o.pos = UnityObjectToClipPos(float4(worldPos, 1.0));
                #if defined(SOFTPARTICLES_ON)
                o.projPos = ComputeScreenPos(o.pos);
                COMPUTE_EYEDEPTH(o.projPos.z);
                #endif
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                fixed4 col = i.color;
                #if defined(SOFTPARTICLES_ON)
                float sceneZ = LinearEyeDepth(SAMPLE_DEPTH_TEXTURE_PROJ(_CameraDepthTexture, UNITY_PROJ_COORD(i.projPos)));
                float partZ = i.projPos.z;
                col.a *= saturate(_InvFade * (sceneZ - partZ));
                #endif
                return col * tex2D(_MainTex, i.texcoord);
            }
            ENDCG
        }
    }
}
''')

# ==============================================================================
# 2. UIEffect / Coffee.UIEffects SHADERS (v3 ParameterTexture format)
# ==============================================================================

w(UIEFFECT_DIR, "UIEffect.cginc", r'''
#ifndef UI_EFFECT_INCLUDED
#define UI_EFFECT_INCLUDED

sampler2D _ParamTex;

fixed3 RgbToHsv(fixed3 c) {
    fixed4 K = fixed4(0.0, -1.0 / 3.0, 2.0 / 3.0, -1.0);
    fixed4 p = lerp(fixed4(c.bg, K.wz), fixed4(c.gb, K.xy), step(c.b, c.g));
    fixed4 q = lerp(fixed4(p.xyw, c.r), fixed4(c.r, p.yzx), step(p.x, c.r));
    fixed d = q.x - min(q.w, q.y);
    fixed e = 1.0e-4;
    return fixed3(abs(q.z + (q.w - q.y) / (6.0 * d + e)), d / (q.x + e), q.x);
}

fixed3 HsvToRgb(fixed3 c) {
    fixed4 K = fixed4(1.0, 2.0 / 3.0, 1.0 / 3.0, 3.0);
    fixed3 p = abs(frac(c.xxx + K.xyz) * 6.0 - K.www);
    return c.z * lerp(K.xxx, saturate(p - K.xxx), c.y);
}

float2 UnpackToVec2(float value)
{
    const int PACKER_STEP = 4096;
    const int PRECISION = PACKER_STEP - 1;
    float2 unpacked;
    unpacked.x = (value % PACKER_STEP) / PRECISION;
    value = floor(value / PACKER_STEP);
    unpacked.y = (value % PACKER_STEP) / PRECISION;
    return unpacked;
}

float3 UnpackToVec3(float value)
{
    const int PACKER_STEP = 256;
    const int PRECISION = PACKER_STEP - 1;
    float3 unpacked;
    unpacked.x = (value % PACKER_STEP) / PRECISION;
    value = floor(value / PACKER_STEP);
    unpacked.y = (value % PACKER_STEP) / PRECISION;
    value = floor(value / PACKER_STEP);
    unpacked.z = (value % PACKER_STEP) / PRECISION;
    return unpacked;
}

float4 UnpackToVec4(float value)
{
    const int PACKER_STEP = 64;
    const int PRECISION = PACKER_STEP - 1;
    float4 unpacked;
    unpacked.x = (value % PACKER_STEP) / PRECISION;
    value = floor(value / PACKER_STEP);
    unpacked.y = (value % PACKER_STEP) / PRECISION;
    value = floor(value / PACKER_STEP);
    unpacked.z = (value % PACKER_STEP) / PRECISION;
    value = floor(value / PACKER_STEP);
    unpacked.w = (value % PACKER_STEP) / PRECISION;
    return unpacked;
}

fixed4 ApplyColorEffect(half4 color, half4 factor)
{
    #if FILL
    color.rgb = lerp(color.rgb, factor.rgb, factor.a);
    #elif ADD
    color.rgb += factor.rgb * factor.a;
    #elif SUBTRACT
    color.rgb -= factor.rgb * factor.a;
    #else
    color.rgb = lerp(color.rgb, color.rgb * factor.rgb, factor.a);
    #endif

    #if CUTOFF
    color.a *= factor.a;
    #endif

    return color;
}

fixed4 ApplyToneEffect(fixed4 color, fixed factor)
{
    #ifdef GRAYSCALE
    fixed luma = dot(color.rgb, fixed3(0.22, 0.707, 0.071));
    color.rgb = lerp(color.rgb, fixed3(luma, luma, luma), factor);
    #elif SEPIA
    fixed luma = dot(color.rgb, fixed3(0.22, 0.707, 0.071));
    color.rgb = lerp(color.rgb, luma * fixed3(1.07, 0.74, 0.43), factor);
    #elif NEGA
    color.rgb = lerp(color.rgb, 1.0 - color.rgb, factor);
    #endif
    return color;
}

fixed4 Tex2DBlurring(sampler2D tex, half2 texcood, half2 blur, half4 mask)
{
    #if FASTBLUR && EX
    const int KERNEL_SIZE = 5;
    const float KERNEL_[5] = { 0.2486, 0.7046, 1.0, 0.7046, 0.2486 };
    #elif MEDIUMBLUR
    const int KERNEL_SIZE = 5;
    const float KERNEL_[5] = { 0.2486, 0.7046, 1.0, 0.7046, 0.2486 };
    #elif DETAILBLUR
    const int KERNEL_SIZE = 7;
    const float KERNEL_[7] = { 0.1719, 0.4566, 0.8204, 1.0, 0.8204, 0.4566, 0.1719 };
    #else
    const int KERNEL_SIZE = 3;
    const float KERNEL_[3] = { 0.4566, 1.0, 0.4566 };
    #endif

    float4 o = 0;
    float sum = 0;
    float2 shift = 0;
    for (int x = 0; x < KERNEL_SIZE; x++)
    {
        shift.x = blur.x * (float(x) - KERNEL_SIZE / 2);
        for (int y = 0; y < KERNEL_SIZE; y++)
        {
            shift.y = blur.y * (float(y) - KERNEL_SIZE / 2);
            float2 uv = texcood + shift;
            float weight = KERNEL_[x] * KERNEL_[y];
            sum += weight;
            #if EX
            half2 valid = step(mask.xy, uv) * step(uv, mask.zw);
            fixed4 s = tex2D(tex, uv);
            s = lerp(fixed4(0.5, 0.5, 0.5, 0), s, valid.x * valid.y);
            o += s * weight;
            #else
            o += tex2D(tex, uv) * weight;
            #endif
        }
    }
    return o / sum;
}

fixed4 Tex2DBlurring(sampler2D tex, half2 texcood, half2 blur)
{
    return Tex2DBlurring(tex, texcood, blur, half4(0,0,1,1));
}
#endif
''')

w(UIEFFECT_DIR, "UIEffect_Default.shader", r'''
Shader "Hidden/UI/Default (UIEffect)"
{
    Properties
    {
        [PerRendererData] _MainTex ("Main Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        _ParamTex ("Parameter Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "IgnoreProjector"="True" "RenderType"="Transparent" "PreviewType"="Plane" "CanUseSpriteAtlas"="True" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off
        Lighting Off
        ZWrite Off
        ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #pragma multi_compile __ GRAYSCALE SEPIA NEGA PIXEL
            #pragma multi_compile __ ADD SUBTRACT FILL
            #pragma multi_compile __ FASTBLUR MEDIUMBLUR DETAILBLUR
            #pragma multi_compile __ EX
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "UIEffect.cginc"

            struct appdata_t {
                float4 vertex : POSITION;
                float4 color : COLOR;
                float2 texcoord : TEXCOORD0;
                #if EX
                float2 uvMask : TEXCOORD1;
                #endif
            };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                half2 texcoord : TEXCOORD0;
                float4 worldPosition : TEXCOORD1;
                half eparam : TEXCOORD2;
                #if EX
                half4 uvMask : TEXCOORD3;
                #endif
            };

            sampler2D _MainTex;
            float4 _MainTex_TexelSize;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.worldPosition = IN.vertex;
                OUT.vertex = UnityObjectToClipPos(OUT.worldPosition);
                // UIEffect packs UV in [-0.5, 1.5] scaled into [0, 4095] via (uv + 0.5) * 2048? Wait: DXBC does UnpackToVec2 * 2 - 0.5 -> uv * (1/4096) * 2 = uv * 0.00048828125 - 0.5!
                OUT.texcoord = (UnpackToVec2(IN.texcoord.x) * (4095.0 / 2048.0)) - 0.5;
                OUT.eparam = IN.texcoord.y;
                OUT.color = IN.color * _Color;
                #if EX
                OUT.uvMask = half4(UnpackToVec2(IN.uvMask.x), UnpackToVec2(IN.uvMask.y));
                #endif
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                fixed4 param = tex2D(_ParamTex, float2(0.25, IN.eparam));
                fixed effectFactor = param.x;
                fixed colorFactor = param.y;
                fixed blurFactor = param.z;

                half2 uv = IN.texcoord;
                #if PIXEL
                half2 pixelSize = max(half2(2, 2), (1.0 - effectFactor * 0.95) * _MainTex_TexelSize.zw);
                uv = round(uv * pixelSize) / pixelSize;
                #endif

                #if defined(FASTBLUR) || defined(MEDIUMBLUR) || defined(DETAILBLUR)
                    #if EX
                    half4 color = Tex2DBlurring(_MainTex, uv, blurFactor * _MainTex_TexelSize.xy * 2, IN.uvMask);
                    #else
                    half4 color = Tex2DBlurring(_MainTex, uv, blurFactor * _MainTex_TexelSize.xy * 2);
                    #endif
                #else
                half4 color = tex2D(_MainTex, uv);
                #endif

                color += _TextureSampleAdd;
                color = ApplyToneEffect(color, effectFactor);
                color = ApplyColorEffect(color, half4(IN.color.rgb, colorFactor));

                color.a *= UnityGet2DClipping(IN.worldPosition.xy, _ClipRect);
                color.a *= IN.color.a;

                #ifdef UNITY_UI_ALPHACLIP
                clip(color.a - 0.001);
                #endif
                return color;
            }
            ENDCG
        }
    }
}
''')

w(UIEFFECT_DIR, "UIEffect_UIDissolve.shader", r'''
Shader "Hidden/UI/Default (UIDissolve)"
{
    Properties
    {
        [PerRendererData] _MainTex ("Main Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        [Header(Dissolve)] _TransitionTex ("Transition Texture (A)", 2D) = "white" {}
        _ParamTex ("Parameter Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "IgnoreProjector"="True" "RenderType"="Transparent" "PreviewType"="Plane" "CanUseSpriteAtlas"="True" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off Lighting Off ZWrite Off ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #pragma multi_compile __ ADD SUBTRACT FILL
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "UIEffect.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                half2 texcoord : TEXCOORD0;
                float4 worldPosition : TEXCOORD1;
                half3 eparam : TEXCOORD2;
            };

            sampler2D _MainTex;
            sampler2D _TransitionTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.worldPosition = IN.vertex;
                OUT.vertex = UnityObjectToClipPos(OUT.worldPosition);
                OUT.texcoord = UnpackToVec2(IN.texcoord.x);
                OUT.eparam = UnpackToVec3(IN.texcoord.y);
                OUT.color = IN.color * _Color;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                fixed4 color = (tex2D(_MainTex, IN.texcoord) + _TextureSampleAdd) * IN.color;
                color.a *= UnityGet2DClipping(IN.worldPosition.xy, _ClipRect);

                float alpha = tex2D(_TransitionTex, IN.eparam.xy).a;
                fixed4 param1 = tex2D(_ParamTex, float2(0.25, IN.eparam.z));
                fixed4 param2 = tex2D(_ParamTex, float2(0.75, IN.eparam.z));
                float location = param1.x;
                float width = param1.y;
                float softness = param1.z;

                float factor = alpha - location * (1.0 + width * 0.25) + width * 0.25;
                float edgeLerp = step(factor, color.a);
                float dissolveAlpha = saturate((factor * 32.0) / softness);
                float edgeColorLerp = saturate(((width * 0.25 - factor) * 16.0) / softness);

                color = lerp(color, ApplyColorEffect(color, param2), edgeLerp * edgeColorLerp);
                color.a *= dissolveAlpha;

                #ifdef UNITY_UI_ALPHACLIP
                clip(color.a - 0.001);
                #endif
                return color;
            }
            ENDCG
        }
    }
}
''')

w(UIEFFECT_DIR, "UIEffect_UIHsvModifier.shader", r'''
Shader "Hidden/UI/Default (UIHsvModifier)"
{
    Properties
    {
        [PerRendererData] _MainTex ("Main Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        _ParamTex ("Parameter Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "IgnoreProjector"="True" "RenderType"="Transparent" "PreviewType"="Plane" "CanUseSpriteAtlas"="True" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off Lighting Off ZWrite Off ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "UIEffect.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                half2 texcoord : TEXCOORD0;
                half eparam : TEXCOORD2;
                float4 worldPosition : TEXCOORD1;
            };

            sampler2D _MainTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.worldPosition = IN.vertex;
                OUT.vertex = UnityObjectToClipPos(OUT.worldPosition);
                OUT.texcoord = UnpackToVec2(IN.texcoord.x);
                OUT.eparam = IN.texcoord.y;
                OUT.color = IN.color * _Color;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                half4 color = tex2D(_MainTex, IN.texcoord);
                half3 hsv = RgbToHsv(color.rgb);
                half4 param1 = tex2D(_ParamTex, float2(0.25, IN.eparam));
                half4 param2 = tex2D(_ParamTex, float2(0.75, IN.eparam));

                half3 range = abs(hsv - param1.xyz);
                half3 diff = min(range, 1.0 - range);
                diff.yz *= 0.1;
                fixed affected = step(max(max(diff.x, diff.y), diff.z), param1.w);
                hsv += (param2.xyz - 0.5) * affected;
                hsv.yz = saturate(hsv.yz);
                color.rgb = HsvToRgb(hsv);

                color.a *= UnityGet2DClipping(IN.worldPosition.xy, _ClipRect);
                color = (color + _TextureSampleAdd) * IN.color;

                #ifdef UNITY_UI_ALPHACLIP
                clip(color.a - 0.001);
                #endif
                return color;
            }
            ENDCG
        }
    }
}
''')

w(UIEFFECT_DIR, "UIEffect_UIShiny.shader", r'''
Shader "Hidden/UI/Default (UIShiny)"
{
    Properties
    {
        [PerRendererData] _MainTex ("Main Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        _ParamTex ("Parameter Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "IgnoreProjector"="True" "RenderType"="Transparent" "PreviewType"="Plane" "CanUseSpriteAtlas"="True" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off Lighting Off ZWrite Off ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "UIEffect.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                half2 texcoord : TEXCOORD0;
                half2 eparam : TEXCOORD2;
                float4 worldPosition : TEXCOORD1;
            };

            sampler2D _MainTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.worldPosition = IN.vertex;
                OUT.vertex = UnityObjectToClipPos(OUT.worldPosition);
                OUT.texcoord = UnpackToVec2(IN.texcoord.x);
                OUT.eparam = UnpackToVec2(IN.texcoord.y);
                OUT.color = IN.color * _Color;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                half4 color = (tex2D(_MainTex, IN.texcoord) + _TextureSampleAdd) * IN.color;
                color.a *= UnityGet2DClipping(IN.worldPosition.xy, _ClipRect);

                #ifdef UNITY_UI_ALPHACLIP
                clip(color.a - 0.001);
                #endif

                fixed4 param1 = tex2D(_ParamTex, float2(0.25, IN.eparam.y));
                fixed4 param2 = tex2D(_ParamTex, float2(0.75, IN.eparam.y));
                fixed location = param1.x * 2.0 - 0.5;
                fixed width = param1.y;
                fixed soft = param1.z;
                fixed brightness = param1.w;
                fixed gloss = param2.x;

                fixed normalized = 1.0 - saturate(abs((IN.eparam.x - location) / width));
                fixed shinePower = smoothstep(0, soft, normalized);
                fixed3 reflectColor = lerp(fixed3(1, 1, 1), color.rgb * 7.0, gloss);
                color.rgb += color.a * (shinePower * 0.5) * brightness * reflectColor;
                return color;
            }
            ENDCG
        }
    }
}
''')

w(UIEFFECT_DIR, "UIEffect_ShinyCustom_UIShiny.shader", r'''
Shader "Hidden/UI/ShinyCustom (UIShiny)"
{
    Properties
    {
        [PerRendererData] _MainTex ("Main Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        _ParamTex ("Parameter Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "IgnoreProjector"="True" "RenderType"="Transparent" "PreviewType"="Plane" "CanUseSpriteAtlas"="True" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off Lighting Off ZWrite Off ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "UIEffect.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                half2 texcoord : TEXCOORD0;
                half2 eparam : TEXCOORD2;
                float4 worldPosition : TEXCOORD1;
            };

            sampler2D _MainTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.worldPosition = IN.vertex;
                OUT.vertex = UnityObjectToClipPos(OUT.worldPosition);
                OUT.texcoord = UnpackToVec2(IN.texcoord.x);
                OUT.eparam = UnpackToVec2(IN.texcoord.y);
                OUT.color = IN.color * _Color;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                half4 baseCol = tex2D(_MainTex, IN.texcoord) + _TextureSampleAdd;
                half4 color = baseCol;
                color.a *= UnityGet2DClipping(IN.worldPosition.xy, _ClipRect);

                #ifdef UNITY_UI_ALPHACLIP
                clip(color.a - 0.001);
                #endif

                fixed4 param1 = tex2D(_ParamTex, float2(0.25, IN.eparam.y));
                fixed4 param2 = tex2D(_ParamTex, float2(0.75, IN.eparam.y));
                fixed location = param1.x * 2.0 - 0.5;
                fixed width = param1.y;
                fixed soft = param1.z;
                fixed brightness = param1.w;
                fixed gloss = param2.x;

                fixed normalized = 1.0 - saturate(abs((IN.eparam.x - location) / width));
                fixed shinePower = smoothstep(0, soft, normalized);
                fixed3 reflectColor = lerp(fixed3(1, 1, 1), baseCol.rgb * 7.0, gloss);
                color.rgb += color.a * (shinePower * 0.5) * brightness * reflectColor;
                if (length(abs(baseCol.rgb - color.rgb)) < 0.3)
                    return fixed4(0, 0, 0, 0);
                return color;
            }
            ENDCG
        }
    }
}
''')

w(UIEFFECT_DIR, "UIEffect_UITransition.shader", r'''
Shader "Hidden/UI/Default (UITransition)"
{
    Properties
    {
        [PerRendererData] _MainTex ("Main Texture", 2D) = "white" {}
        _Color ("Tint", Color) = (1,1,1,1)
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
        [Toggle(UNITY_UI_ALPHACLIP)] _UseUIAlphaClip ("Use Alpha Clip", Float) = 0
        [Header(Transition)] _TransitionTex ("Transition Texture (A)", 2D) = "white" {}
        _ParamTex ("Parameter Texture", 2D) = "white" {}
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "IgnoreProjector"="True" "RenderType"="Transparent" "PreviewType"="Plane" "CanUseSpriteAtlas"="True" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off Lighting Off ZWrite Off ZTest [unity_GUIZTestMode]
        Blend SrcAlpha OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass
        {
            Name "Default"
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #pragma multi_compile __ FADE CUTOFF DISSOLVE
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "UIEffect.cginc"

            struct appdata_t { float4 vertex : POSITION; float4 color : COLOR; float2 texcoord : TEXCOORD0; };
            struct v2f {
                float4 vertex : SV_POSITION;
                fixed4 color : COLOR;
                half2 texcoord : TEXCOORD0;
                float4 worldPosition : TEXCOORD1;
                half3 eparam : TEXCOORD2;
            };

            sampler2D _MainTex;
            sampler2D _TransitionTex;
            fixed4 _Color;
            fixed4 _TextureSampleAdd;
            float4 _ClipRect;

            v2f vert(appdata_t IN)
            {
                v2f OUT;
                OUT.worldPosition = IN.vertex;
                OUT.vertex = UnityObjectToClipPos(OUT.worldPosition);
                OUT.texcoord = UnpackToVec2(IN.texcoord.x);
                OUT.eparam = UnpackToVec3(IN.texcoord.y);
                OUT.color = IN.color * _Color;
                return OUT;
            }

            fixed4 frag(v2f IN) : SV_Target
            {
                half4 color = tex2D(_MainTex, IN.texcoord) + _TextureSampleAdd;
                color.a *= UnityGet2DClipping(IN.worldPosition.xy, _ClipRect);

                fixed4 param = tex2D(_ParamTex, float2(0.25, IN.eparam.z));
                float effectFactor = param.x;
                #if FADE
                fixed alpha = tex2D(_TransitionTex, IN.eparam.xy).a;
                color.a = saturate(alpha + (effectFactor * 2.0 - 1.0));
                #elif CUTOFF
                fixed alpha = tex2D(_TransitionTex, IN.eparam.xy).a;
                color.a = step(0.001, color.a * alpha - (1.0 - effectFactor));
                #elif DISSOLVE
                fixed alpha = tex2D(_TransitionTex, IN.eparam.xy).a;
                fixed width = param.y / 4.0;
                fixed softness = param.z;
                fixed4 dissolveColor = tex2D(_ParamTex, float2(0.75, IN.eparam.z));
                float factor = alpha - (1.0 - effectFactor) * (1.0 + width) + width;
                fixed edgeLerp = step(factor, color.a) * saturate((width - factor) * 16.0 / softness);
                color = lerp(color, fixed4(dissolveColor.rgb, 1.0), edgeLerp);
                color.a *= saturate(factor * 32.0 / softness);
                #endif

                color *= IN.color;
                #ifdef UNITY_UI_ALPHACLIP
                clip(color.a - 0.001);
                #endif
                return color;
            }
            ENDCG
        }
    }
}
''')

# ==============================================================================
# 3. TextMeshPro Fixed/* (5 shaders)
# ==============================================================================

TMP_FIXED_SDF_COMMON = r'''
    Properties {
        _FaceTex ("Face Texture", 2D) = "white" {}
        _FaceUVSpeedX ("Face UV Speed X", Range(-5, 5)) = 0.0
        _FaceUVSpeedY ("Face UV Speed Y", Range(-5, 5)) = 0.0
        _FaceColor ("Face Color", Color) = (1,1,1,1)
        _FaceDilate ("Face Dilate", Range(-1,1)) = 0

        _OutlineColor ("Outline Color", Color) = (0,0,0,1)
        _OutlineTex ("Outline Texture", 2D) = "white" {}
        _OutlineUVSpeedX ("Outline UV Speed X", Range(-5, 5)) = 0.0
        _OutlineUVSpeedY ("Outline UV Speed Y", Range(-5, 5)) = 0.0
        _OutlineWidth ("Outline Thickness", Range(0, 1)) = 0
        _OutlineSoftness ("Outline Softness", Range(0,1)) = 0

        _Bevel ("Bevel", Range(0,1)) = 0.5
        _BevelOffset ("Bevel Offset", Range(-0.5,0.5)) = 0
        _BevelWidth ("Bevel Width", Range(-0.5,0.5)) = 0
        _BevelClamp ("Bevel Clamp", Range(0,1)) = 0
        _BevelRoundness ("Bevel Roundness", Range(0,1)) = 0

        _LightAngle ("Light Angle", Range(0.0, 6.2831853)) = 3.1416
        _SpecularColor ("Specular", Color) = (1,1,1,1)
        _SpecularPower ("Specular", Range(0,4)) = 2.0
        _Reflectivity ("Reflectivity", Range(5.0,15.0)) = 10.0
        _Diffuse ("Diffuse", Range(0,1)) = 0.5
        _Ambient ("Ambient", Range(1,0)) = 0.5

        _BumpMap ("Normal map", 2D) = "bump" {}
        _BumpOutline ("Bump Outline", Range(0,1)) = 0
        _BumpFace ("Bump Face", Range(0,1)) = 0

        _ReflectFaceColor ("Reflection Color", Color) = (0,0,0,1)
        _ReflectOutlineColor("Reflection Color", Color) = (0,0,0,1)
        _Cube ("Reflection Cubemap", Cube) = "black" {}
        _EnvMatrixRotation ("Texture Rotation", vector) = (0, 0, 0, 0)

        _UnderlayColor ("Border Color", Color) = (0,0,0, 0.5)
        _UnderlayOffsetX ("Border OffsetX", Range(-1,1)) = 0
        _UnderlayOffsetY ("Border OffsetY", Range(-1,1)) = 0
        _UnderlayDilate ("Border Dilate", Range(-1,1)) = 0
        _UnderlaySoftness ("Border Softness", Range(0,1)) = 0

        _GlowColor ("Color", Color) = (0, 1, 0, 0.5)
        _GlowOffset ("Offset", Range(-1, 1)) = 0
        _GlowInner ("Inner", Range(0, 1)) = 0.05
        _GlowOuter ("Outer", Range(0, 1)) = 0.05
        _GlowPower ("Falloff", Range(1, 0)) = 0.75

        _WeightNormal ("Weight Normal", float) = 0
        _WeightBold ("Weight Bold", float) = 0.5

        _ShaderFlags ("Flags", float) = 0
        _ScaleRatioA ("Scale RatioA", float) = 1
        _ScaleRatioB ("Scale RatioB", float) = 1
        _ScaleRatioC ("Scale RatioC", float) = 1

        _MainTex ("Font Atlas", 2D) = "white" {}
        _TextureWidth ("Texture Width", float) = 512
        _TextureHeight ("Texture Height", float) = 512
        _GradientScale ("Gradient Scale", float) = 5.0
        _ScaleX ("Scale X", float) = 1.0
        _ScaleY ("Scale Y", float) = 1.0
        _PerspectiveFilter ("Perspective Correction", Range(0, 1)) = 0.875

        _VertexOffsetX ("Vertex OffsetX", float) = 0
        _VertexOffsetY ("Vertex OffsetY", float) = 0

        _MaskCoord ("Mask Coordinates", vector) = (0, 0, 32767, 32767)
        _ClipRect ("Clip Rect", vector) = (-32767, -32767, 32767, 32767)
        _MaskSoftnessX ("Mask SoftnessX", float) = 0
        _MaskSoftnessY ("Mask SoftnessY", float) = 0

        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
    }
'''

TMP_FIXED_SDF_SUB = r'''
        Tags { "Queue"="{QUEUE}" "IgnoreProjector"="True" "RenderType"="Transparent" }
        Stencil {
            Ref [_Stencil]
            Comp [_StencilComp]
            Pass [_StencilOp]
            ReadMask [_StencilReadMask]
            WriteMask [_StencilWriteMask]
        }
        Cull Off
        ZWrite Off
        Lighting Off
        Fog { Mode Off }
        ZTest {ZTEST}
        Blend One OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass {
            Name "Outline"
            CGPROGRAM
            #pragma target 3.0
            #pragma vertex VertShader
            #pragma fragment PixShader
            #pragma multi_compile __ UNITY_UI_CLIP_RECT
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "../TMP/TMPro_Properties.cginc"
            #include "../TMP/TMPro.cginc"

            struct vertex_t {
                float4 position : POSITION;
                float3 normal : NORMAL;
                fixed4 color : COLOR;
                float2 texcoord0 : TEXCOORD0;
                float2 texcoord1 : TEXCOORD1;
            };
            struct pixel_t {
                float4 position : SV_POSITION;
                fixed4 color : COLOR;
                float2 atlas : TEXCOORD0;
                float4 param : TEXCOORD1;
                float4 mask : TEXCOORD2;
                float3 viewDir : TEXCOORD3;
                float4 textures : TEXCOORD5;
            };
            float4 _FaceTex_ST;
            float4 _OutlineTex_ST;

            pixel_t VertShader(vertex_t input) {
                pixel_t output;
                UNITY_INITIALIZE_OUTPUT(pixel_t, output);
                float bold = step(input.texcoord1.y, 0);
                float4 vert = input.position;
                vert.x += _VertexOffsetX;
                vert.y += _VertexOffsetY;
                float4 vPosition = UnityObjectToClipPos(vert);
                float2 pixelSize = vPosition.w;
                pixelSize /= float2(_ScaleX, _ScaleY) * abs(mul((float2x2)UNITY_MATRIX_P, _ScreenParams.xy));
                float scale = rsqrt(dot(pixelSize, pixelSize));
                scale *= abs(input.texcoord1.y) * _GradientScale;
                if (UNITY_MATRIX_P[3][3] == 0) scale = lerp(abs(scale) * (1 - _PerspectiveFilter), scale, abs(dot(UnityObjectToWorldNormal(input.normal.xyz), normalize(WorldSpaceViewDir(vert)))));
                float weight = (lerp(_WeightNormal, _WeightBold, bold) / 4.0 + _FaceDilate) * _ScaleRatioA * 0.5;
                float bias = (0.5 - weight) + (0.5 / scale);
                float alphaClip = (1.0 - _OutlineWidth * _ScaleRatioA - _OutlineSoftness * _ScaleRatioA) / 2.0 - (0.5 / scale) - weight;
                float4 clampedRect = clamp(_ClipRect, -2e10, 2e10);
                float2 textureUV = UnpackUV(input.texcoord1.x);
                output.position = vPosition;
                output.color = input.color;
                output.atlas = input.texcoord0;
                output.param = float4(alphaClip, scale, bias, weight);
                output.mask = half4(vert.xy * 2 - clampedRect.xy - clampedRect.zw, 0.25 / (0.25 * half2(_MaskSoftnessX, _MaskSoftnessY) + pixelSize.xy));
                output.viewDir = mul((float3x3)_EnvMatrix, _WorldSpaceCameraPos.xyz - mul(unity_ObjectToWorld, vert).xyz);
                output.textures = float4(TRANSFORM_TEX(textureUV, _FaceTex), TRANSFORM_TEX(textureUV, _OutlineTex));
                return output;
            }

            fixed4 PixShader(pixel_t input) : SV_Target {
                float c = tex2D(_MainTex, input.atlas).a;
                clip(c - input.param.x);
                float scale = input.param.y;
                float bias = input.param.z;
                float outline = _OutlineWidth * _ScaleRatioA * scale;
                float softness = _OutlineSoftness * _ScaleRatioA * scale;
                half d = (bias - c) * scale - outline * 0.5;
                half sd = 1.0 - saturate((d + softness * 0.5) / (1.0 + softness));
                fixed4 outlineColor = tex2D(_OutlineTex, input.textures.zw + float2(_OutlineUVSpeedX, _OutlineUVSpeedY) * _Time.y) * _OutlineColor;
                outlineColor.rgb *= outlineColor.a;
                fixed4 res = outlineColor * sd * input.color.a;
                #if UNITY_UI_CLIP_RECT
                half2 m = saturate((_ClipRect.zw - _ClipRect.xy - abs(input.mask.xy)) * input.mask.zw);
                res *= m.x * m.y;
                #endif
                #if UNITY_UI_ALPHACLIP
                clip(res.a - 0.001);
                #endif
                return res;
            }
            ENDCG
        }

        Pass {
            Name "Base"
            CGPROGRAM
            #pragma target 3.0
            #pragma vertex VertShader
            #pragma fragment PixShader
            #pragma multi_compile __ UNITY_UI_CLIP_RECT
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "../TMP/TMPro_Properties.cginc"
            #include "../TMP/TMPro.cginc"

            struct vertex_t {
                float4 position : POSITION;
                float3 normal : NORMAL;
                fixed4 color : COLOR;
                float2 texcoord0 : TEXCOORD0;
                float2 texcoord1 : TEXCOORD1;
            };
            struct pixel_t {
                float4 position : SV_POSITION;
                fixed4 color : COLOR;
                float2 atlas : TEXCOORD0;
                float4 param : TEXCOORD1;
                float4 mask : TEXCOORD2;
                float3 viewDir : TEXCOORD3;
                float4 textures : TEXCOORD5;
            };
            float4 _FaceTex_ST;
            float4 _OutlineTex_ST;

            pixel_t VertShader(vertex_t input) {
                pixel_t output;
                UNITY_INITIALIZE_OUTPUT(pixel_t, output);
                float bold = step(input.texcoord1.y, 0);
                float4 vert = input.position;
                vert.x += _VertexOffsetX;
                vert.y += _VertexOffsetY;
                float4 vPosition = UnityObjectToClipPos(vert);
                float2 pixelSize = vPosition.w;
                pixelSize /= float2(_ScaleX, _ScaleY) * abs(mul((float2x2)UNITY_MATRIX_P, _ScreenParams.xy));
                float scale = rsqrt(dot(pixelSize, pixelSize));
                scale *= abs(input.texcoord1.y) * _GradientScale;
                if (UNITY_MATRIX_P[3][3] == 0) scale = lerp(abs(scale) * (1 - _PerspectiveFilter), scale, abs(dot(UnityObjectToWorldNormal(input.normal.xyz), normalize(WorldSpaceViewDir(vert)))));
                float weight = (lerp(_WeightNormal, _WeightBold, bold) / 4.0 + _FaceDilate) * _ScaleRatioA * 0.5;
                float bias = (0.5 - weight) + (0.5 / scale);
                float4 clampedRect = clamp(_ClipRect, -2e10, 2e10);
                float2 textureUV = UnpackUV(input.texcoord1.x);
                output.position = vPosition;
                output.color = input.color;
                output.atlas = input.texcoord0;
                output.param = float4(0, scale, bias, weight);
                output.mask = half4(vert.xy * 2 - clampedRect.xy - clampedRect.zw, 0.25 / (0.25 * half2(_MaskSoftnessX, _MaskSoftnessY) + pixelSize.xy));
                output.viewDir = mul((float3x3)_EnvMatrix, _WorldSpaceCameraPos.xyz - mul(unity_ObjectToWorld, vert).xyz);
                output.textures = float4(TRANSFORM_TEX(textureUV, _FaceTex), TRANSFORM_TEX(textureUV, _OutlineTex));
                return output;
            }

            fixed4 PixShader(pixel_t input) : SV_Target {
                float c = tex2D(_MainTex, input.atlas).a;
                float scale = input.param.y;
                float bias = input.param.z;
                float softness = _OutlineSoftness * _ScaleRatioA * scale;
                half d = (bias - c) * scale;
                half sd = 1.0 - saturate((d + softness * 0.5) / (1.0 + softness));
                fixed4 faceColor = fixed4(input.color.rgb * _FaceColor.rgb, _FaceColor.a);
                faceColor *= tex2D(_FaceTex, input.textures.xy + float2(_FaceUVSpeedX, _FaceUVSpeedY) * _Time.y);
                faceColor.rgb *= faceColor.a;
                fixed4 res = faceColor * sd * input.color.a;
                #if UNITY_UI_CLIP_RECT
                half2 m = saturate((_ClipRect.zw - _ClipRect.xy - abs(input.mask.xy)) * input.mask.zw);
                res *= m.x * m.y;
                #endif
                #if UNITY_UI_ALPHACLIP
                clip(res.a - 0.001);
                #endif
                return res;
            }
            ENDCG
        }
    }
'''

w(TMP_FIXED_DIR, "TMP_Fixed_SDF.shader",
  'Shader "TextMeshPro Fixed/Distance Field" {\n' + TMP_FIXED_SDF_COMMON +
  '\n    SubShader {' + TMP_FIXED_SDF_SUB.replace("{QUEUE}", "Transparent").replace("{ZTEST}", "[unity_GUIZTestMode]") + '\n    Fallback "TextMeshPro/Mobile/Distance Field"\n}\n')

w(TMP_FIXED_DIR, "TMP_Fixed_SDF_Overlay.shader",
  'Shader "TextMeshPro Fixed/Distance Field Overlay" {\n' + TMP_FIXED_SDF_COMMON +
  '\n    SubShader {' + TMP_FIXED_SDF_SUB.replace("{QUEUE}", "Overlay").replace("{ZTEST}", "Always") + '\n    Fallback "TextMeshPro/Mobile/Distance Field"\n}\n')

TMP_FIXED_MOBILE_PROPS = r'''
    Properties {
        _FaceColor ("Face Color", Color) = (1,1,1,1)
        _FaceDilate ("Face Dilate", Range(-1,1)) = 0
        _OutlineColor ("Outline Color", Color) = (0,0,0,1)
        _OutlineWidth ("Outline Thickness", Range(0,1)) = 0
        _OutlineSoftness ("Outline Softness", Range(0,1)) = 0
        _UnderlayColor ("Border Color", Color) = (0,0,0,.5)
        _UnderlayOffsetX ("Border OffsetX", Range(-1,1)) = 0
        _UnderlayOffsetY ("Border OffsetY", Range(-1,1)) = 0
        _UnderlayDilate ("Border Dilate", Range(-1,1)) = 0
        _UnderlaySoftness ("Border Softness", Range(0,1)) = 0
        _WeightNormal ("Weight Normal", float) = 0
        _WeightBold ("Weight Bold", float) = .5
        _ShaderFlags ("Flags", float) = 0
        _ScaleRatioA ("Scale RatioA", float) = 1
        _ScaleRatioB ("Scale RatioB", float) = 1
        _ScaleRatioC ("Scale RatioC", float) = 1
        _MainTex ("Font Atlas", 2D) = "white" {}
        _TextureWidth ("Texture Width", float) = 512
        _TextureHeight ("Texture Height", float) = 512
        _GradientScale ("Gradient Scale", float) = 5.0
        _ScaleX ("Scale X", float) = 1.0
        _ScaleY ("Scale Y", float) = 1.0
        _PerspectiveFilter ("Perspective Correction", Range(0, 1)) = 0.875
        _VertexOffsetX ("Vertex OffsetX", float) = 0
        _VertexOffsetY ("Vertex OffsetY", float) = 0
        _ClipRect ("Clip Rect", vector) = (-32767, -32767, 32767, 32767)
        _MaskSoftnessX ("Mask SoftnessX", float) = 0
        _MaskSoftnessY ("Mask SoftnessY", float) = 0
        {EXTRA_PROPS}
        _StencilComp ("Stencil Comparison", Float) = 8
        _Stencil ("Stencil ID", Float) = 0
        _StencilOp ("Stencil Operation", Float) = 0
        _StencilWriteMask ("Stencil Write Mask", Float) = 255
        _StencilReadMask ("Stencil Read Mask", Float) = 255
        _ColorMask ("Color Mask", Float) = 15
    }
'''

TMP_FIXED_MOBILE_BODY = r'''
        Tags { "Queue"="{QUEUE}" "IgnoreProjector"="True" "RenderType"="Transparent" }
        Stencil { Ref [_Stencil] Comp [_StencilComp] Pass [_StencilOp] ReadMask [_StencilReadMask] WriteMask [_StencilWriteMask] }
        Cull Off
        ZWrite Off
        Lighting Off
        Fog { Mode Off }
        ZTest {ZTEST}
        Blend One OneMinusSrcAlpha
        ColorMask [_ColorMask]

        Pass {
            Name "Outline"
            CGPROGRAM
            #pragma vertex VertShader
            #pragma fragment PixShader
            #pragma multi_compile __ UNITY_UI_CLIP_RECT
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "../TMP/TMPro_Properties.cginc"

            {MASK_VARS}
            struct vertex_t { float4 vertex : POSITION; float3 normal : NORMAL; fixed4 color : COLOR; float2 texcoord0 : TEXCOORD0; float2 texcoord1 : TEXCOORD1; };
            struct pixel_t {
                float4 vertex : SV_POSITION;
                fixed4 faceColor : COLOR;
                fixed4 outlineColor : COLOR1;
                float4 texcoord0 : TEXCOORD0;
                half4 param : TEXCOORD1;
                half4 mask : TEXCOORD2;
            };
            pixel_t VertShader(vertex_t input) {
                pixel_t output;
                UNITY_INITIALIZE_OUTPUT(pixel_t, output);
                float bold = step(input.texcoord1.y, 0);
                float4 vert = input.vertex;
                vert.x += _VertexOffsetX; vert.y += _VertexOffsetY;
                float4 vPosition = UnityObjectToClipPos(vert);
                float2 pixelSize = vPosition.w;
                pixelSize /= float2(_ScaleX, _ScaleY) * abs(mul((float2x2)UNITY_MATRIX_P, _ScreenParams.xy));
                float scale = rsqrt(dot(pixelSize, pixelSize));
                scale *= abs(input.texcoord1.y) * _GradientScale;
                if (UNITY_MATRIX_P[3][3] == 0) scale = lerp(abs(scale) * (1 - _PerspectiveFilter), scale, abs(dot(UnityObjectToWorldNormal(input.normal.xyz), normalize(WorldSpaceViewDir(vert)))));
                float weight = (lerp(_WeightNormal, _WeightBold, bold) / 4.0 + _FaceDilate) * _ScaleRatioA * 0.5;
                scale /= 1 + (_OutlineSoftness * _ScaleRatioA * scale);
                float bias = (0.5 - weight) * scale - 0.5;
                float outline = _OutlineWidth * _ScaleRatioA * 0.5 * scale;
                fixed4 faceColor = fixed4(input.color.rgb, input.color.a) * _FaceColor;
                faceColor.rgb *= faceColor.a;
                fixed4 outlineColor = _OutlineColor;
                outlineColor.a *= input.color.a;
                outlineColor.rgb *= outlineColor.a;
                outlineColor = lerp(faceColor, outlineColor, sqrt(min(1.0, outline * 2)));
                float4 clampedRect = clamp(_ClipRect, -2e10, 2e10);
                float2 maskUV = (vert.xy - clampedRect.xy) / (clampedRect.zw - clampedRect.xy);
                output.vertex = vPosition;
                output.faceColor = faceColor;
                output.outlineColor = outlineColor;
                output.texcoord0 = float4(input.texcoord0, maskUV);
                output.param = half4(scale, bias - outline, bias + outline, bias);
                output.mask = half4(vert.xy * 2 - clampedRect.xy - clampedRect.zw, 0.25 / (0.25 * half2(_MaskSoftnessX, _MaskSoftnessY) + pixelSize.xy));
                return output;
            }
            fixed4 PixShader(pixel_t input) : SV_Target {
                half d = tex2D(_MainTex, input.texcoord0.xy).a * input.param.x;
                half4 c = input.faceColor * saturate(d - input.param.w);
                {MASK_CODE}
                #if UNITY_UI_CLIP_RECT
                half2 m = saturate((_ClipRect.zw - _ClipRect.xy - abs(input.mask.xy)) * input.mask.zw);
                c *= m.x * m.y;
                #endif
                #if UNITY_UI_ALPHACLIP
                clip(c.a - 0.001);
                #endif
                return c;
            }
            ENDCG
        }

        Pass {
            Name "Base"
            CGPROGRAM
            #pragma vertex VertShader
            #pragma fragment PixShader
            #pragma multi_compile __ UNITY_UI_CLIP_RECT
            #pragma multi_compile __ UNITY_UI_ALPHACLIP
            #include "UnityCG.cginc"
            #include "UnityUI.cginc"
            #include "../TMP/TMPro_Properties.cginc"

            {MASK_VARS}
            struct vertex_t { float4 vertex : POSITION; float3 normal : NORMAL; fixed4 color : COLOR; float2 texcoord0 : TEXCOORD0; float2 texcoord1 : TEXCOORD1; };
            struct pixel_t {
                float4 vertex : SV_POSITION;
                fixed4 faceColor : COLOR;
                float4 texcoord0 : TEXCOORD0;
                half4 param : TEXCOORD1;
                half4 mask : TEXCOORD2;
            };
            pixel_t VertShader(vertex_t input) {
                pixel_t output;
                UNITY_INITIALIZE_OUTPUT(pixel_t, output);
                float bold = step(input.texcoord1.y, 0);
                float4 vert = input.vertex;
                vert.x += _VertexOffsetX; vert.y += _VertexOffsetY;
                float4 vPosition = UnityObjectToClipPos(vert);
                float2 pixelSize = vPosition.w;
                pixelSize /= float2(_ScaleX, _ScaleY) * abs(mul((float2x2)UNITY_MATRIX_P, _ScreenParams.xy));
                float scale = rsqrt(dot(pixelSize, pixelSize));
                scale *= abs(input.texcoord1.y) * _GradientScale;
                if (UNITY_MATRIX_P[3][3] == 0) scale = lerp(abs(scale) * (1 - _PerspectiveFilter), scale, abs(dot(UnityObjectToWorldNormal(input.normal.xyz), normalize(WorldSpaceViewDir(vert)))));
                float weight = (lerp(_WeightNormal, _WeightBold, bold) / 4.0 + _FaceDilate) * _ScaleRatioA * 0.5;
                scale /= 1 + (_OutlineSoftness * _ScaleRatioA * scale);
                float bias = (0.5 - weight) * scale - 0.5;
                fixed4 faceColor = fixed4(input.color.rgb, input.color.a) * _FaceColor;
                faceColor.rgb *= faceColor.a;
                float4 clampedRect = clamp(_ClipRect, -2e10, 2e10);
                float2 maskUV = (vert.xy - clampedRect.xy) / (clampedRect.zw - clampedRect.xy);
                output.vertex = vPosition;
                output.faceColor = faceColor;
                output.texcoord0 = float4(input.texcoord0, maskUV);
                output.param = half4(scale, bias, bias, bias);
                output.mask = half4(vert.xy * 2 - clampedRect.xy - clampedRect.zw, 0.25 / (0.25 * half2(_MaskSoftnessX, _MaskSoftnessY) + pixelSize.xy));
                return output;
            }
            fixed4 PixShader(pixel_t input) : SV_Target {
                half d = tex2D(_MainTex, input.texcoord0.xy).a * input.param.x;
                half4 c = input.faceColor * saturate(d - input.param.w);
                {MASK_CODE}
                #if UNITY_UI_CLIP_RECT
                half2 m = saturate((_ClipRect.zw - _ClipRect.xy - abs(input.mask.xy)) * input.mask.zw);
                c *= m.x * m.y;
                #endif
                #if UNITY_UI_ALPHACLIP
                clip(c.a - 0.001);
                #endif
                return c;
            }
            ENDCG
        }
    }
'''

MASK_VARS_STR = r'''
            float _MaskWipeControl;
            float _MaskEdgeSoftness;
            fixed4 _MaskEdgeColor;
            int _MaskInverse;
'''
MASK_CODE_STR = r'''
                half maskAlpha = tex2D(_MaskTex, input.texcoord0.zw).a;
                float invMask = (_MaskInverse != 0 ? 1.0 : 0.0) - maskAlpha;
                float wipe = saturate((abs(invMask) + (1.0 - _MaskWipeControl) * _MaskEdgeSoftness - _MaskWipeControl) / _MaskEdgeSoftness);
                fixed4 edgeCol = _MaskEdgeColor;
                edgeCol.rgb *= c.a;
                c.rgb = lerp(edgeCol.rgb, c.rgb, wipe);
                c *= wipe;
'''

w(TMP_FIXED_DIR, "TMP_Fixed_SDF_Mobile.shader",
  'Shader "TextMeshPro Fixed/Mobile/Distance Field" {\n' +
  TMP_FIXED_MOBILE_PROPS.replace("{EXTRA_PROPS}", "") +
  '\n    SubShader {' + TMP_FIXED_MOBILE_BODY.replace("{QUEUE}", "Transparent").replace("{ZTEST}", "[unity_GUIZTestMode]").replace("{MASK_VARS}", "").replace("{MASK_CODE}", "") + '\n}\n')

w(TMP_FIXED_DIR, "TMP_Fixed_SDF_Mobile_Overlay.shader",
  'Shader "TextMeshPro Fixed/Mobile/Distance Field Overlay" {\n' +
  TMP_FIXED_MOBILE_PROPS.replace("{EXTRA_PROPS}", "") +
  '\n    SubShader {' + TMP_FIXED_MOBILE_BODY.replace("{QUEUE}", "Overlay").replace("{ZTEST}", "Always").replace("{MASK_VARS}", "").replace("{MASK_CODE}", "") + '\n}\n')

w(TMP_FIXED_DIR, "TMP_Fixed_SDF_Mobile_Masking.shader",
  'Shader "TextMeshPro Fixed/Mobile/Distance Field - Masking" {\n' +
  TMP_FIXED_MOBILE_PROPS.replace("{EXTRA_PROPS}", '_MaskTex ("Mask Texture", 2D) = "white" {}\n        _MaskInverse ("Inverse", Float) = 0\n        _MaskEdgeColor ("Edge Color", Color) = (1,1,1,1)\n        _MaskEdgeSoftness ("Edge Softness", Range(0,1)) = 0.01\n        _MaskWipeControl ("Wipe Position", Range(0,1)) = 0.5') +
  '\n    SubShader {' + TMP_FIXED_MOBILE_BODY.replace("{QUEUE}", "Transparent").replace("{ZTEST}", "[unity_GUIZTestMode]").replace("{MASK_VARS}", MASK_VARS_STR).replace("{MASK_CODE}", MASK_CODE_STR) + '\n}\n')

print("Generated all Custom, UIEffect, and TMP_Fixed shaders cleanly!")
