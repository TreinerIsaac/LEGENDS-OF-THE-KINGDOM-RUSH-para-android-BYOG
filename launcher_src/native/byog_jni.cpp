#include <jni.h>
#include <android/log.h>
#include <dlfcn.h>
#include <pthread.h>
#include <string>
#include <cstring>
#include "lz4_codec.h"

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "LOKByog", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "LOKByog", __VA_ARGS__)

namespace {

typedef struct _MonoDomain MonoDomain;
typedef struct _MonoAssembly MonoAssembly;
typedef struct _MonoImage MonoImage;
typedef struct _MonoClass MonoClass;
typedef struct _MonoMethod MonoMethod;
typedef struct _MonoObject MonoObject;
typedef struct _MonoString MonoString;

typedef void (*fn_mono_set_assemblies_path)(const char*);
typedef void (*fn_mono_dllmap_insert)(MonoImage*, const char*, const char*, const char*, const char*);
typedef MonoDomain* (*fn_mono_jit_init_version)(const char*, const char*);
typedef void (*fn_mono_jit_cleanup)(MonoDomain*);
typedef MonoAssembly* (*fn_mono_domain_assembly_open)(MonoDomain*, const char*);
typedef MonoImage* (*fn_mono_assembly_get_image)(MonoAssembly*);
typedef MonoClass* (*fn_mono_class_from_name)(MonoImage*, const char*, const char*);
typedef MonoMethod* (*fn_mono_class_get_method_from_name)(MonoClass*, const char*, int);
typedef MonoString* (*fn_mono_string_new)(MonoDomain*, const char*);
typedef MonoObject* (*fn_mono_runtime_invoke)(MonoMethod*, void*, void**, MonoObject**);
typedef MonoString* (*fn_mono_object_to_string)(MonoObject*, MonoObject**);
typedef char* (*fn_mono_string_to_utf8)(MonoString*);
typedef void (*fn_mono_free)(void*);

static JavaVM* g_jvm = nullptr;
static pthread_mutex_t g_cbMutex = PTHREAD_MUTEX_INITIALIZER;
static jobject g_callback = nullptr;
static jmethodID g_onProgressMid = nullptr;

static void throwJavaException(JNIEnv* env, const std::string& msg) {
    jclass excCls = env->FindClass("java/lang/RuntimeException");
    if (excCls) env->ThrowNew(excCls, msg.c_str());
}

} // namespace

extern "C" void byog_report_progress(int percent, const char* message) {
    LOGI("[%d%%] %s", percent, message ? message : "");
    pthread_mutex_lock(&g_cbMutex);
    JavaVM* vm = g_jvm;
    jobject cb = g_callback;
    jmethodID mid = g_onProgressMid;
    if (vm && cb && mid) {
        JNIEnv* env = nullptr;
        bool attached = false;
        if (vm->GetEnv(reinterpret_cast<void**>(&env), JNI_VERSION_1_6) == JNI_EDETACHED) {
            if (vm->AttachCurrentThread(&env, nullptr) == 0) {
                attached = true;
            }
        }
        if (env) {
            jstring jmsg = env->NewStringUTF(message ? message : "");
            env->CallVoidMethod(cb, mid, static_cast<jint>(percent), jmsg);
            if (env->ExceptionCheck()) {
                env->ExceptionClear();
            }
            if (jmsg) env->DeleteLocalRef(jmsg);
            if (attached) vm->DetachCurrentThread();
        }
    }
    pthread_mutex_unlock(&g_cbMutex);
}

extern "C" JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM* vm, void*) {
    g_jvm = vm;
    return JNI_VERSION_1_6;
}

extern "C" JNIEXPORT void JNICALL
Java_com_byog_loklauncher_ByogNative_runPatcher(
    JNIEnv* env, jclass,
    jstring jMonoLibPath,
    jstring jAssembliesPath,
    jstring jPatcherDllPath,
    jstring jPcDataDir,
    jstring jByogBaseDir,
    jstring jOutputObbPath,
    jstring jBuildId,
    jobject jCallback) {

    const char* monoLibPath = env->GetStringUTFChars(jMonoLibPath, nullptr);
    const char* assembliesPath = env->GetStringUTFChars(jAssembliesPath, nullptr);
    const char* patcherDllPath = env->GetStringUTFChars(jPatcherDllPath, nullptr);
    const char* pcDataDir = env->GetStringUTFChars(jPcDataDir, nullptr);
    const char* byogBaseDir = env->GetStringUTFChars(jByogBaseDir, nullptr);
    const char* outputObbPath = env->GetStringUTFChars(jOutputObbPath, nullptr);
    const char* buildId = env->GetStringUTFChars(jBuildId, nullptr);

    pthread_mutex_lock(&g_cbMutex);
    if (g_callback) {
        env->DeleteGlobalRef(g_callback);
        g_callback = nullptr;
    }
    g_onProgressMid = nullptr;
    if (jCallback) {
        jclass cbCls = env->GetObjectClass(jCallback);
        if (cbCls) {
            g_onProgressMid = env->GetMethodID(cbCls, "onProgress", "(ILjava/lang/String;)V");
            if (g_onProgressMid) g_callback = env->NewGlobalRef(jCallback);
            env->DeleteLocalRef(cbCls);
        }
    }
    pthread_mutex_unlock(&g_cbMutex);

    void* monoHandle = dlopen(monoLibPath, RTLD_NOW | RTLD_GLOBAL);
    if (!monoHandle) {
        std::string err = std::string("dlopen failed for Mono: ") + (dlerror() ? dlerror() : "unknown");
        LOGE("%s", err.c_str());
        throwJavaException(env, err);
        goto cleanup_strings;
    }

    {
        auto p_set_assemblies = reinterpret_cast<fn_mono_set_assemblies_path>(dlsym(monoHandle, "mono_set_assemblies_path"));
        auto p_dllmap_insert = reinterpret_cast<fn_mono_dllmap_insert>(dlsym(monoHandle, "mono_dllmap_insert"));
        auto p_jit_init_version = reinterpret_cast<fn_mono_jit_init_version>(dlsym(monoHandle, "mono_jit_init_version"));
        auto p_jit_cleanup = reinterpret_cast<fn_mono_jit_cleanup>(dlsym(monoHandle, "mono_jit_cleanup"));
        auto p_domain_asm_open = reinterpret_cast<fn_mono_domain_assembly_open>(dlsym(monoHandle, "mono_domain_assembly_open"));
        auto p_asm_get_image = reinterpret_cast<fn_mono_assembly_get_image>(dlsym(monoHandle, "mono_assembly_get_image"));
        auto p_class_from_name = reinterpret_cast<fn_mono_class_from_name>(dlsym(monoHandle, "mono_class_from_name"));
        auto p_method_from_name = reinterpret_cast<fn_mono_class_get_method_from_name>(dlsym(monoHandle, "mono_class_get_method_from_name"));
        auto p_string_new = reinterpret_cast<fn_mono_string_new>(dlsym(monoHandle, "mono_string_new"));
        auto p_runtime_invoke = reinterpret_cast<fn_mono_runtime_invoke>(dlsym(monoHandle, "mono_runtime_invoke"));
        auto p_obj_to_str = reinterpret_cast<fn_mono_object_to_string>(dlsym(monoHandle, "mono_object_to_string"));
        auto p_str_to_utf8 = reinterpret_cast<fn_mono_string_to_utf8>(dlsym(monoHandle, "mono_string_to_utf8"));
        auto p_mono_free = reinterpret_cast<fn_mono_free>(dlsym(monoHandle, "mono_free"));

        if (!p_set_assemblies || !p_jit_init_version || !p_domain_asm_open || !p_asm_get_image ||
            !p_class_from_name || !p_method_from_name || !p_string_new || !p_runtime_invoke) {
            throwJavaException(env, "Missing required Mono symbols in libmonobdwgc-2.0.so");
            goto cleanup_strings;
        }

        Dl_info selfInfo{};
        if (dladdr(reinterpret_cast<void*>(&byog_lz4_compress), &selfInfo) && selfInfo.dli_fname && p_dllmap_insert) {
            LOGI("Mapping P/Invoke 'byogpatcher' -> %s", selfInfo.dli_fname);
            p_dllmap_insert(nullptr, "byogpatcher", nullptr, selfInfo.dli_fname, nullptr);
        }

        p_set_assemblies(assembliesPath);
        MonoDomain* domain = p_jit_init_version("ByogPatcherDomain", "v4.0.30319");
        if (!domain) {
            throwJavaException(env, "mono_jit_init_version failed");
            goto cleanup_strings;
        }

        MonoAssembly* asmPatcher = p_domain_asm_open(domain, patcherDllPath);
        if (!asmPatcher) {
            if (p_jit_cleanup) p_jit_cleanup(domain);
            throwJavaException(env, std::string("Failed to open assembly: ") + patcherDllPath);
            goto cleanup_strings;
        }

        MonoImage* img = p_asm_get_image(asmPatcher);
        MonoClass* cls = img ? p_class_from_name(img, "LOKByog", "ByogPatcher") : nullptr;
        MonoMethod* mtd = cls ? p_method_from_name(cls, "RunFromNative", 4) : nullptr;
        if (!mtd) {
            if (p_jit_cleanup) p_jit_cleanup(domain);
            throwJavaException(env, "Could not locate LOKByog.ByogPatcher::RunFromNative(4)");
            goto cleanup_strings;
        }

        void* args[4];
        args[0] = p_string_new(domain, pcDataDir);
        args[1] = p_string_new(domain, byogBaseDir);
        args[2] = p_string_new(domain, outputObbPath);
        args[3] = p_string_new(domain, buildId);

        MonoObject* exc = nullptr;
        p_runtime_invoke(mtd, nullptr, args, &exc);
        if (exc) {
            std::string errMsg = "Managed exception inside ByogPatcher";
            if (p_obj_to_str && p_str_to_utf8) {
                MonoObject* strExc = nullptr;
                MonoString* ms = p_obj_to_str(exc, &strExc);
                if (ms) {
                    char* utf8 = p_str_to_utf8(ms);
                    if (utf8) {
                        errMsg = utf8;
                        if (p_mono_free) p_mono_free(utf8);
                    }
                }
            }
            LOGE("Patcher managed failure: %s", errMsg.c_str());
            if (p_jit_cleanup) p_jit_cleanup(domain);
            throwJavaException(env, errMsg);
            goto cleanup_strings;
        }

        if (p_jit_cleanup) p_jit_cleanup(domain);
    }

cleanup_strings:
    pthread_mutex_lock(&g_cbMutex);
    if (g_callback) {
        env->DeleteGlobalRef(g_callback);
        g_callback = nullptr;
    }
    g_onProgressMid = nullptr;
    pthread_mutex_unlock(&g_cbMutex);

    env->ReleaseStringUTFChars(jMonoLibPath, monoLibPath);
    env->ReleaseStringUTFChars(jAssembliesPath, assembliesPath);
    env->ReleaseStringUTFChars(jPatcherDllPath, patcherDllPath);
    env->ReleaseStringUTFChars(jPcDataDir, pcDataDir);
    env->ReleaseStringUTFChars(jByogBaseDir, byogBaseDir);
    env->ReleaseStringUTFChars(jOutputObbPath, outputObbPath);
    env->ReleaseStringUTFChars(jBuildId, buildId);
}
