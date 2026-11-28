package com.byog.loklauncher;

import android.content.Context;
import android.content.pm.PackageInfo;
import java.io.File;

public final class ByogNative {
    public static final String BUILD_ID = "lok-byog-obb-v1";

    static {
        System.loadLibrary("byogpatcher");
    }

    public static File getPrivateObbFolder(Context ctx) {
        File dir = new File(ctx.getFilesDir(), "game_obb");
        if (!dir.exists()) dir.mkdirs();
        return dir;
    }

    public static File getExpectedObbFile(Context ctx) {
        int verCode = 1;
        try {
            PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            verCode = pi.versionCode;
        } catch (Exception ignored) {
        }
        return new File(getPrivateObbFolder(ctx), "main." + verCode + "." + ctx.getPackageName() + ".obb");
    }

    public interface ProgressCallback {
        void onProgress(int percent, String message);
    }

    public static native void runPatcher(
        String monoLibPath,
        String assembliesPath,
        String patcherDllPath,
        String pcDataDir,
        String byogBaseDir,
        String outputObbPath,
        String buildId,
        ProgressCallback callback
    );
}
