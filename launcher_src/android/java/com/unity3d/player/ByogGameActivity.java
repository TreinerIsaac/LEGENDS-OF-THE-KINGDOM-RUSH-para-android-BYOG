package com.unity3d.player;

import android.content.Intent;
import android.content.pm.PackageInfo;
import android.os.Bundle;
import java.io.File;

public class ByogGameActivity extends UnityPlayerActivity {
    public static final String BUILD_ID = "lok-byog-obb-v1";

    public static File getPrivateObbFolder(android.content.Context ctx) {
        File dir = new File(ctx.getFilesDir(), "game_obb");
        if (!dir.exists()) dir.mkdirs();
        return dir;
    }

    public static File getExpectedObbFile(android.content.Context ctx) {
        int verCode = 1;
        try {
            PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            verCode = pi.versionCode;
        } catch (Exception ignored) {
        }
        return new File(getPrivateObbFolder(ctx), "main." + verCode + "." + ctx.getPackageName() + ".obb");
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        File obb = getExpectedObbFile(this);
        if (!obb.isFile() || obb.length() < 1024 * 1024) {
            Intent intent = new Intent();
            intent.setClassName(this, "com.byog.loklauncher.LauncherActivity");
            intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
            finish();
            return;
        }
        super.onCreate(savedInstanceState);
    }

    @Override
    public File getObbDir() {
        return getPrivateObbFolder(this);
    }

    @Override
    public File[] getObbDirs() {
        return new File[] { getPrivateObbFolder(this) };
    }
}
