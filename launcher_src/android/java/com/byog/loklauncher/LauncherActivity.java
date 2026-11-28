package com.byog.loklauncher;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import android.text.method.ScrollingMovementMethod;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.File;
import java.util.Locale;

public class LauncherActivity extends Activity {
    private static final int REQ_PICK_TREE = 101;
    private static final int REQ_PICK_ZIP = 102;

    private TextView _statusText;
    private ProgressBar _progressBar;
    private TextView _logView;
    private Button _playBtn;
    private Button _importFolderBtn;
    private Button _importZipBtn;
    private Button _clearBtn;
    private boolean _busy = false;
    private final StringBuilder _logBuf = new StringBuilder();

    private final ResultReceiver _patchReceiver = new ResultReceiver(new Handler(Looper.getMainLooper())) {
        @Override
        protected void onReceiveResult(int resultCode, Bundle resultData) {
            if (resultData == null) return;
            String msg = resultData.getString(PatcherService.KEY_MESSAGE, "");
            int pct = resultData.getInt(PatcherService.KEY_PERCENT, 0);
            if (resultCode == PatcherService.RESULT_PROGRESS) {
                _progressBar.setVisibility(View.VISIBLE);
                _progressBar.setProgress(pct);
                appendLog("[" + pct + "%] " + msg);
            } else if (resultCode == PatcherService.RESULT_DONE) {
                _busy = false;
                _progressBar.setProgress(100);
                appendLog("[DONE] " + msg);
                refreshState();
            } else if (resultCode == PatcherService.RESULT_ERROR) {
                _busy = false;
                _progressBar.setVisibility(View.GONE);
                appendLog("[ERROR] " + msg);
                refreshState();
                new AlertDialog.Builder(LauncherActivity.this)
                    .setTitle("Conversion Failed")
                    .setMessage(msg)
                    .setPositiveButton("OK", null)
                    .show();
            }
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildUi();
        refreshState();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (!_busy) refreshState();
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private GradientDrawable cardBg(int colorHex, int strokeHex) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(colorHex);
        gd.setCornerRadius(dp(12));
        if (strokeHex != 0) gd.setStroke(dp(1), strokeHex);
        return gd;
    }

    private Button makeButton(String text, int bgColor, int textColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(textColor);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setBackground(cardBg(bgColor, 0));
        b.setPadding(dp(16), dp(12), dp(16), dp(12));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(10);
        b.setLayoutParams(lp);
        return b;
    }

    private void buildUi() {
        ScrollView rootScroll = new ScrollView(this);
        rootScroll.setFillViewport(true);
        rootScroll.setBackgroundColor(Color.parseColor("#130E0C"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20), dp(24), dp(20), dp(24));
        rootScroll.addView(root);

        TextView title = new TextView(this);
        title.setText("Legends of Kingdom Rush");
        title.setTextColor(Color.parseColor("#F4D37C"));
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 24);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("Android BYOG Launcher (Bring Your Own Steam Copy)");
        subtitle.setTextColor(Color.parseColor("#B9A89B"));
        subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        subLp.bottomMargin = dp(18);
        subtitle.setLayoutParams(subLp);
        root.addView(subtitle);

        // Status Card
        LinearLayout statusCard = new LinearLayout(this);
        statusCard.setOrientation(LinearLayout.VERTICAL);
        statusCard.setBackground(cardBg(Color.parseColor("#211916"), Color.parseColor("#47352B")));
        statusCard.setPadding(dp(16), dp(14), dp(16), dp(14));
        LinearLayout.LayoutParams scLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        scLp.bottomMargin = dp(16);
        statusCard.setLayoutParams(scLp);

        _statusText = new TextView(this);
        _statusText.setTextColor(Color.parseColor("#EFE5DC"));
        _statusText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        statusCard.addView(_statusText);

        _progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        _progressBar.setMax(100);
        _progressBar.setVisibility(View.GONE);
        LinearLayout.LayoutParams pbLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        pbLp.topMargin = dp(10);
        _progressBar.setLayoutParams(pbLp);
        statusCard.addView(_progressBar);
        root.addView(statusCard);

        // Action Buttons
        _playBtn = makeButton("Play Game", Color.parseColor("#D49B2A"), Color.parseColor("#18100A"));
        _playBtn.setOnClickListener(v -> launchGame());
        root.addView(_playBtn);

        _importFolderBtn = makeButton("Import from Steam Folder (legends_Data)", Color.parseColor("#352822"), Color.parseColor("#F0E6DC"));
        _importFolderBtn.setOnClickListener(v -> pickFolder());
        root.addView(_importFolderBtn);

        _importZipBtn = makeButton("Import from .zip Archive", Color.parseColor("#352822"), Color.parseColor("#F0E6DC"));
        _importZipBtn.setOnClickListener(v -> pickZip());
        root.addView(_importZipBtn);

        _clearBtn = makeButton("Delete Converted Data", Color.parseColor("#4E201D"), Color.parseColor("#F6D5D2"));
        _clearBtn.setOnClickListener(v -> confirmClear());
        root.addView(_clearBtn);

        TextView hint = new TextView(this);
        hint.setText(
            "How to use:\n" +
            "1. Copy your Steam 'Legends of Kingdom Rush' folder (or 'legends_Data' / a .zip of it) to your device.\n" +
            "2. Tap Import Folder or Import .zip and select it.\n" +
            "3. Wait for on-device shader, texture & IL conversion, then tap Play Game.\n" +
            "Requires a 32-bit ARMv7-capable Android device."
        );
        hint.setTextColor(Color.parseColor("#A59387"));
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        LinearLayout.LayoutParams hLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        hLp.topMargin = dp(6);
        hLp.bottomMargin = dp(12);
        hint.setLayoutParams(hLp);
        root.addView(hint);

        _logView = new TextView(this);
        _logView.setBackground(cardBg(Color.parseColor("#0D0A09"), Color.parseColor("#2E231D")));
        _logView.setTextColor(Color.parseColor("#C7BAAC"));
        _logView.setTypeface(Typeface.MONOSPACE);
        _logView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        _logView.setPadding(dp(12), dp(12), dp(12), dp(12));
        _logView.setMovementMethod(new ScrollingMovementMethod());
        _logView.setGravity(Gravity.TOP);
        LinearLayout.LayoutParams lvLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(180));
        _logView.setLayoutParams(lvLp);
        root.addView(_logView);

        setContentView(rootScroll);
    }

    private void refreshState() {
        File obb = ByogNative.getExpectedObbFile(this);
        boolean ready = obb.isFile() && obb.length() > 10 * 1024 * 1024;
        if (_busy) {
            _statusText.setText("Status: Converting game data on device...");
        } else if (ready) {
            double mb = obb.length() / (1024.0 * 1024.0);
            _statusText.setText(String.format(Locale.US, "Status: Ready to Play (OBB %.1f MB)", mb));
            _progressBar.setVisibility(View.GONE);
        } else {
            _statusText.setText("Status: No game data imported yet.");
            _progressBar.setVisibility(View.GONE);
        }

        _playBtn.setEnabled(!_busy && ready);
        _playBtn.setAlpha((!_busy && ready) ? 1.0f : 0.4f);
        _importFolderBtn.setEnabled(!_busy);
        _importZipBtn.setEnabled(!_busy);
        _clearBtn.setEnabled(!_busy && ready);
        _clearBtn.setAlpha((!_busy && ready) ? 1.0f : 0.4f);
    }

    private void appendLog(String line) {
        _logBuf.append(line).append('\n');
        _logView.setText(_logBuf.toString());
        _logView.post(() -> {
            if (_logView.getLayout() != null) {
                int scrollAmount = _logView.getLayout().getLineTop(_logView.getLineCount()) - _logView.getHeight();
                if (scrollAmount > 0) _logView.scrollTo(0, scrollAmount);
            }
        });
    }

    private void pickFolder() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        startActivityForResult(i, REQ_PICK_TREE);
    }

    private void pickZip() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[] { "application/zip", "application/x-zip-compressed", "application/octet-stream" });
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivityForResult(i, REQ_PICK_ZIP);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();

        if (requestCode == REQ_PICK_TREE) {
            try {
                getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Exception ignored) {}
            startConversion(PatcherService.ACTION_IMPORT_TREE, uri);
        } else if (requestCode == REQ_PICK_ZIP) {
            startConversion(PatcherService.ACTION_IMPORT_ZIP, uri);
        }
    }

    private void startConversion(String action, Uri uri) {
        _busy = true;
        _logBuf.setLength(0);
        _logView.setText("");
        _progressBar.setProgress(0);
        _progressBar.setVisibility(View.VISIBLE);
        refreshState();
        appendLog("Starting import from: " + uri);

        Intent svc = new Intent(this, PatcherService.class);
        svc.setAction(action);
        svc.setData(uri);
        svc.putExtra(PatcherService.EXTRA_RECEIVER, _patchReceiver);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(svc);
        } else {
            startService(svc);
        }
    }

    private void launchGame() {
        Intent i = new Intent();
        i.setClassName(this, "com.unity3d.player.ByogGameActivity");
        startActivity(i);
    }

    private void confirmClear() {
        new AlertDialog.Builder(this)
            .setTitle("Delete Converted Data?")
            .setMessage("This removes the converted Android OBB data. Your original Steam folder/.zip is untouched.")
            .setPositiveButton("Delete", (d, w) -> {
                File obb = ByogNative.getExpectedObbFile(this);
                if (obb.exists()) obb.delete();
                appendLog("Removed converted OBB.");
                refreshState();
            })
            .setNegativeButton("Cancel", null)
            .show();
    }
}
