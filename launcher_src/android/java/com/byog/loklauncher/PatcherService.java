package com.byog.loklauncher;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.res.AssetManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import android.os.ResultReceiver;
import android.provider.DocumentsContract;
import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

public class PatcherService extends Service {
    public static final String ACTION_IMPORT_TREE = "com.byog.loklauncher.IMPORT_TREE";
    public static final String ACTION_IMPORT_ZIP = "com.byog.loklauncher.IMPORT_ZIP";
    public static final String EXTRA_URI = "uri";
    public static final String EXTRA_RECEIVER = "receiver";

    public static final int RESULT_PROGRESS = 1;
    public static final int RESULT_DONE = 2;
    public static final int RESULT_ERROR = 3;
    public static final String KEY_PERCENT = "percent";
    public static final String KEY_MESSAGE = "message";

    private static final String CHANNEL_ID = "lok_byog_patcher";
    private static final int NOTIF_ID = 1001;
    private volatile boolean _running = false;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || _running) return START_NOT_STICKY;
        final String action = intent.getAction();
        final Uri uri = intent.getData();
        final ResultReceiver receiver = intent.getParcelableExtra(EXTRA_RECEIVER);
        if (uri == null) {
            stopSelf();
            return START_NOT_STICKY;
        }

        _running = true;
        startAsForeground("Preparing game files...");

        new Thread(() -> {
            File importDir = new File(getFilesDir(), "pc_import");
            try {
                sendProgress(receiver, 1, "Extracting clean runtime components...");
                File byogBase = new File(getFilesDir(), "byog_base");
                File patcherDir = new File(getFilesDir(), "byog_patcher");
                ensureAssetsExtracted(byogBase, patcherDir);

                deleteRecursive(importDir);
                if (!importDir.mkdirs() && !importDir.isDirectory()) {
                    throw new IOException("Cannot create temp dir: " + importDir);
                }

                if (ACTION_IMPORT_TREE.equals(action)) {
                    copyFromDocumentTree(uri, importDir, receiver);
                } else if (ACTION_IMPORT_ZIP.equals(action)) {
                    extractFromZip(uri, importDir, receiver);
                } else {
                    throw new IllegalArgumentException("Unknown action: " + action);
                }

                validateImportedPcData(importDir);

                File obbOut = ByogNative.getExpectedObbFile(PatcherService.this);
                String nativeDir = getApplicationInfo().nativeLibraryDir;
                String monoSo = new File(nativeDir, "libmonobdwgc-2.0.so").getAbsolutePath();
                String managedDir = new File(byogBase, "Managed").getAbsolutePath();
                String assembliesPath = patcherDir.getAbsolutePath() + ":" + managedDir;
                String patcherDll = new File(patcherDir, "ByogPatcher.dll").getAbsolutePath();

                sendProgress(receiver, 15, "Starting Android asset & IL conversion...");
                ByogNative.runPatcher(
                    monoSo,
                    assembliesPath,
                    patcherDll,
                    importDir.getAbsolutePath(),
                    byogBase.getAbsolutePath(),
                    obbOut.getAbsolutePath(),
                    ByogNative.BUILD_ID,
                    (pct, msg) -> {
                        int mapped = 15 + (int) Math.round(pct * 0.85);
                        sendProgress(receiver, Math.min(100, mapped), msg);
                    }
                );

                deleteRecursive(importDir);
                sendDone(receiver, "Game ready! Tap Play to launch.");
            } catch (Throwable t) {
                deleteRecursive(importDir);
                String err = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
                sendError(receiver, err);
            } finally {
                _running = false;
                stopForeground(true);
                stopSelf();
                // Terminate isolated :patcher process so repeated imports start with a fresh Mono domain
                new Thread(() -> {
                    try { Thread.sleep(400); } catch (InterruptedException ignored) {}
                    System.exit(0);
                }).start();
            }
        }, "ByogPatcherThread").start();

        return START_NOT_STICKY;
    }

    private void startAsForeground(String text) {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && nm != null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "BYOG Game Converter", NotificationManager.IMPORTANCE_LOW);
            nm.createNotificationChannel(ch);
        }
        Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        b.setContentTitle("Legends of Kingdom Rush BYOG")
         .setContentText(text)
         .setSmallIcon(android.R.drawable.stat_sys_download)
         .setOngoing(true);
        startForeground(NOTIF_ID, b.build());
    }

    private void updateNotification(String text) {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        b.setContentTitle("Legends of Kingdom Rush BYOG")
         .setContentText(text)
         .setSmallIcon(android.R.drawable.stat_sys_download)
         .setOngoing(true);
        nm.notify(NOTIF_ID, b.build());
    }

    private void sendProgress(ResultReceiver rr, int pct, String msg) {
        updateNotification("[" + pct + "%] " + msg);
        if (rr != null) {
            Bundle b = new Bundle();
            b.putInt(KEY_PERCENT, pct);
            b.putString(KEY_MESSAGE, msg);
            rr.send(RESULT_PROGRESS, b);
        }
    }

    private void sendDone(ResultReceiver rr, String msg) {
        if (rr != null) {
            Bundle b = new Bundle();
            b.putInt(KEY_PERCENT, 100);
            b.putString(KEY_MESSAGE, msg);
            rr.send(RESULT_DONE, b);
        }
    }

    private void sendError(ResultReceiver rr, String msg) {
        if (rr != null) {
            Bundle b = new Bundle();
            b.putString(KEY_MESSAGE, msg);
            rr.send(RESULT_ERROR, b);
        }
    }

    private void ensureAssetsExtracted(File byogBase, File patcherDir) throws IOException {
        String expectedStamp = "1";
        try {
            expectedStamp = String.valueOf(getPackageManager().getPackageInfo(getPackageName(), 0).lastUpdateTime);
        } catch (Exception ignored) {
        }
        File stamp = new File(byogBase, ".stamp_v1");
        if (stamp.isFile() && new File(patcherDir, "ByogPatcher.dll").isFile()) {
            try (java.io.FileInputStream fis = new java.io.FileInputStream(stamp)) {
                byte[] buf = new byte[(int) Math.min(stamp.length(), 64)];
                int n = fis.read(buf);
                String current = n > 0 ? new String(buf, 0, n, "UTF-8").trim() : "";
                if (expectedStamp.equals(current)) return;
            } catch (IOException ignored) {
            }
        }
        deleteRecursive(byogBase);
        deleteRecursive(patcherDir);
        copyAssetDir(getAssets(), "byog/base", byogBase);
        copyAssetDir(getAssets(), "byog/patcher", patcherDir);
        try (FileOutputStream fos = new FileOutputStream(stamp)) {
            fos.write(expectedStamp.getBytes("UTF-8"));
        }
    }

    private static void copyAssetDir(AssetManager am, String assetPath, File outDir) throws IOException {
        String[] children = am.list(assetPath);
        if (children == null || children.length == 0) {
            File parent = outDir.getParentFile();
            if (parent != null && !parent.exists()) parent.mkdirs();
            try (InputStream in = am.open(assetPath); FileOutputStream out = new FileOutputStream(outDir)) {
                copyStream(in, out);
            }
            return;
        }
        if (!outDir.exists()) outDir.mkdirs();
        for (String name : children) {
            copyAssetDir(am, assetPath + "/" + name, new File(outDir, name));
        }
    }

    private void copyFromDocumentTree(Uri treeUri, File importDir, ResultReceiver rr) throws IOException {
        sendProgress(rr, 4, "Scanning selected folder...");
        ContentResolver cr = getContentResolver();
        String rootId = DocumentsContract.getTreeDocumentId(treeUri);

        // Support either 'Legends of Kingdom Rush' root OR directly selected 'legends_Data'
        String legendsDataId = findChildDocument(cr, treeUri, rootId, "legends_Data");
        if (legendsDataId == null) {
            if (findChildDocument(cr, treeUri, rootId, "globalgamemanagers") != null &&
                findChildDocument(cr, treeUri, rootId, "Managed") != null) {
                legendsDataId = rootId;
            } else {
                throw new IOException("Could not find 'legends_Data' (with globalgamemanagers + Managed) in the selected folder.");
            }
        }

        sendProgress(rr, 7, "Copying legends_Data files to temporary workspace...");
        copyNeededTreeChildren(cr, treeUri, legendsDataId, "", importDir);
    }

    private static String findChildDocument(ContentResolver cr, Uri treeUri, String parentDocId, String targetName) {
        Uri childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId);
        String[] proj = {
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE
        };
        try (Cursor c = cr.query(childrenUri, proj, null, null, null)) {
            if (c == null) return null;
            while (c.moveToNext()) {
                String docId = c.getString(0);
                String name = c.getString(1);
                if (targetName.equals(name)) return docId;
            }
        }
        return null;
    }

    private static boolean isNeededRelativePath(String relPath) {
        if (relPath.startsWith("Managed/")) return relPath.endsWith(".dll");
        if (relPath.startsWith("StreamingAssets/AssetBundles/Windows/")) {
            String base = relPath.substring("StreamingAssets/AssetBundles/Windows/".length());
            if (base.contains("/")) return false;
            return !base.endsWith(".manifest") && !"Windows.manifest".equals(base) && !"buildlogtep.json".equals(base);
        }
        if (relPath.contains("/")) return false;
        return relPath.equals("globalgamemanagers") ||
               relPath.equals("globalgamemanagers.assets") ||
               relPath.equals("resources.assets") ||
               relPath.equals("sharedassets0.assets") ||
               relPath.equals("ScriptingAssemblies.json") ||
               relPath.equals("RuntimeInitializeOnLoads.json") ||
               relPath.endsWith(".resS") ||
               relPath.endsWith(".resource") ||
               relPath.startsWith("level");
    }

    private void copyNeededTreeChildren(ContentResolver cr, Uri treeUri, String docId, String prefix, File outBase) throws IOException {
        Uri childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, docId);
        String[] proj = {
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE
        };
        try (Cursor c = cr.query(childrenUri, proj, null, null, null)) {
            if (c == null) return;
            while (c.moveToNext()) {
                String childId = c.getString(0);
                String name = c.getString(1);
                String mime = c.getString(2);
                String rel = prefix.isEmpty() ? name : (prefix + "/" + name);
                boolean isDir = DocumentsContract.Document.MIME_TYPE_DIR.equals(mime);
                if (isDir) {
                    if (rel.equals("Managed") || rel.equals("StreamingAssets") || rel.equals("StreamingAssets/AssetBundles") || rel.equals("StreamingAssets/AssetBundles/Windows")) {
                        copyNeededTreeChildren(cr, treeUri, childId, rel, outBase);
                    }
                } else if (isNeededRelativePath(rel)) {
                    File dst = new File(outBase, rel);
                    File p = dst.getParentFile();
                    if (p != null && !p.exists()) p.mkdirs();
                    Uri fileUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, childId);
                    try (InputStream in = cr.openInputStream(fileUri); FileOutputStream out = new FileOutputStream(dst)) {
                        if (in == null) throw new IOException("Cannot open document: " + rel);
                        copyStream(in, out);
                    }
                }
            }
        }
    }

    private void extractFromZip(Uri zipUri, File importDir, ResultReceiver rr) throws IOException {
        sendProgress(rr, 5, "Reading game files from .zip archive...");
        ContentResolver cr = getContentResolver();
        int extracted = 0;
        try (InputStream raw = cr.openInputStream(zipUri);
             ZipInputStream zis = new ZipInputStream(new BufferedInputStream(raw, 65536))) {
            ZipEntry entry;
            while ((entry = zis.getNextEntry()) != null) {
                if (entry.isDirectory()) continue;
                String name = entry.getName().replace('\\', '/');
                if (name.contains("..")) continue;

                String rel = null;
                int idx = name.indexOf("legends_Data/");
                if (idx >= 0) {
                    rel = name.substring(idx + "legends_Data/".length());
                } else if (name.startsWith("Managed/") || name.startsWith("StreamingAssets/") || name.equals("globalgamemanagers")) {
                    rel = name;
                }
                if (rel == null || !isNeededRelativePath(rel)) continue;

                File dst = new File(importDir, rel);
                File p = dst.getParentFile();
                if (p != null && !p.exists()) p.mkdirs();
                try (FileOutputStream out = new FileOutputStream(dst)) {
                    copyStream(zis, out);
                }
                extracted++;
            }
        }
        if (extracted == 0) {
            throw new IOException("No 'legends_Data' files found inside the selected .zip archive.");
        }
    }

    private static void validateImportedPcData(File importDir) throws IOException {
        File[] required = {
            new File(importDir, "globalgamemanagers"),
            new File(importDir, "resources.assets"),
            new File(importDir, "Managed/Ironhide.Legends.dll"),
            new File(importDir, "StreamingAssets/AssetBundles/Windows/images"),
            new File(importDir, "StreamingAssets/AssetBundles/Windows/sounds")
        };
        for (File f : required) {
            if (!f.isFile()) {
                throw new IOException("Missing required Steam file: " + f.getName() + ". Please select a valid PC Steam installation.");
            }
        }
    }

    private static void copyStream(InputStream in, FileOutputStream out) throws IOException {
        byte[] buf = new byte[131072];
        int n;
        while ((n = in.read(buf)) > 0) {
            out.write(buf, 0, n);
        }
    }

    private static void deleteRecursive(File f) {
        if (f == null || !f.exists()) return;
        if (f.isDirectory()) {
            File[] children = f.listFiles();
            if (children != null) {
                for (File c : children) deleteRecursive(c);
            }
        }
        f.delete();
    }
}
