package com.aliabbas.epscalc;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.content.res.AssetManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Map;

/** EPS Calc: the app is a web page in assets/www, run in a WebView. Files are served from
 *  https://appassets.androidplatform.net/ so the page has a proper origin (saved data, WebAssembly). */
public class MainActivity extends Activity {
    static final String HOST = "appassets.androidplatform.net";
    static final int SAVE = 1, PICK = 2;
    WebView web;
    byte[] pending;
    String pendingName;
    boolean installWaiting;          // waiting for the user to allow "Install unknown apps" for EPS Calc

    static final Map<String, String> MIME = new HashMap<>();
    static {
        MIME.put("html", "text/html"); MIME.put("js", "application/javascript"); MIME.put("mjs", "application/javascript");
        MIME.put("css", "text/css"); MIME.put("wasm", "application/wasm"); MIME.put("json", "application/json");
        MIME.put("zip", "application/zip"); MIME.put("png", "image/png"); MIME.put("py", "text/plain");
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(0xff1b5e86);
        web = new WebView(this);
        setContentView(web);
        if (night()) { getWindow().setStatusBarColor(0xff123f5c); web.setBackgroundColor(0xff12171d); }   // no white flash before the page
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setTextZoom(100);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if ("api.github.com".equals(u.getHost()) && "https".equals(u.getScheme())) return null;   // price / invoice sync: straight to GitHub
                if (!HOST.equals(u.getHost())) return new WebResourceResponse("text/plain", "utf-8", null);   // nothing else leaves the app
                String path = u.getPath();
                if (path == null || path.equals("/")) path = "/index.html";
                try {
                    InputStream in = getAssets().open("www" + path, AssetManager.ACCESS_STREAMING);
                    String ext = path.substring(path.lastIndexOf('.') + 1);
                    String mime = MIME.containsKey(ext) ? MIME.get(ext) : "application/octet-stream";
                    WebResourceResponse res = new WebResourceResponse(mime, mime.startsWith("text") || mime.endsWith("javascript") ? "utf-8" : null, in);
                    Map<String, String> h = new HashMap<>();
                    h.put("Access-Control-Allow-Origin", "*");
                    h.put("Cache-Control", "no-cache");
                    res.setResponseHeaders(h);
                    return res;
                } catch (Exception e) {
                    WebResourceResponse res = new WebResourceResponse("text/plain", "utf-8", null);
                    res.setStatusCodeAndReasonPhrase(404, "Not found");
                    return res;
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, String url) {
                return !HOST.equals(Uri.parse(url).getHost());
            }
        });
        web.addJavascriptInterface(new Bridge(), "Android");
        if (b != null) web.restoreState(b);
        else web.loadUrl("https://" + HOST + "/index.html");
    }

    boolean night() {
        int m = getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK;
        return m == android.content.res.Configuration.UI_MODE_NIGHT_YES;
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onPause() {
        web.evaluateJavascript("window.API && persist()", null);
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (installWaiting && canInstall()) { installWaiting = false; startInstaller(); }
    }

    /* ---------- updates: version.json and the APK come from the GitHub release ---------- */
    File updateApk() { File d = new File(getCacheDir(), "update"); d.mkdirs(); return new File(d, "EPS_Calc.apk"); }

    boolean canInstall() {           // PackageManager.canRequestPackageInstalls() (Android 8+), called by name: built against API 23
        if (Build.VERSION.SDK_INT < 26) return true;
        try { return (Boolean) getPackageManager().getClass().getMethod("canRequestPackageInstalls").invoke(getPackageManager()); }
        catch (Exception e) { return true; }
    }

    HttpURLConnection open(String url) throws Exception {
        if (!url.startsWith("https://")) throw new Exception("The update link must start with https://");
        String u = url + (url.contains("?") ? "&" : "?") + "t=" + (System.currentTimeMillis() / 1000);   // no stale copies
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        c.setInstanceFollowRedirects(true);
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        c.setRequestProperty("User-Agent", "EPS-Calc-Updater");
        c.setRequestProperty("Cache-Control", "no-cache");
        int code = c.getResponseCode();
        if (code == 404) throw new Exception("HTTP 404: nothing published at the update link");
        if (code != 200) throw new Exception("HTTP " + code);
        return c;
    }

    void startInstaller() {
        Uri uri = Uri.parse("content://com.aliabbas.epscalc.share/update/EPS_Calc.apk");
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(uri, "application/vnd.android.package-archive");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            startActivity(i);
            js("onUpdateDone(true, 'Android is asking: tap Install. AAES closes and opens again as the new version.')");
        } catch (Exception e) {
            js("onUpdateDone(false, " + JSONObject.quote("Could not open the installer: " + e.getMessage()) + ")");
        }
    }

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x));
        return s.toString();
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.onBack ? onBack() : false", new ValueCallback<String>() {
            public void onReceiveValue(String v) {
                if (!"true".equals(v)) finish();
            }
        });
    }

    void js(final String code) {
        runOnUiThread(new Runnable() { public void run() { web.evaluateJavascript(code, null); } });
    }

    class Bridge {
        @JavascriptInterface
        public void saveFile(final String name, final String mime, String b64) {
            pending = Base64.decode(b64, Base64.DEFAULT);
            pendingName = name;
            runOnUiThread(new Runnable() { public void run() {
                Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType(mime);
                i.putExtra(Intent.EXTRA_TITLE, name);
                try { startActivityForResult(i, SAVE); }
                catch (Exception e) { js("onSaved(false, 'No file saver on this phone')"); }
            }});
        }

        @JavascriptInterface
        public void shareFile(final String name, final String mime, String b64) {
            try {
                File dir = new File(getCacheDir(), "share");
                dir.mkdirs();
                for (File old : dir.listFiles()) old.delete();
                File f = new File(dir, name);
                OutputStream o = new FileOutputStream(f);
                o.write(Base64.decode(b64, Base64.DEFAULT));
                o.close();
                final Uri uri = Uri.parse("content://com.aliabbas.epscalc.share/" + Uri.encode(name));
                runOnUiThread(new Runnable() { public void run() {
                    Intent i = new Intent(Intent.ACTION_SEND);
                    i.setType(mime);
                    i.putExtra(Intent.EXTRA_STREAM, uri);
                    i.setClipData(ClipData.newRawUri(name, uri));
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    startActivity(Intent.createChooser(i, "Share " + name));
                }});
            } catch (Exception e) {
                js("onSaved(false, " + JSONObject.quote("Could not share: " + e.getMessage()) + ")");
            }
        }

        @JavascriptInterface
        public void checkUpdate(final String url) {
            new Thread(new Runnable() { public void run() {
                String out;
                try {
                    HttpURLConnection c = open(url);
                    InputStream in = c.getInputStream();
                    ByteArrayOutputStream bo = new ByteArrayOutputStream();
                    byte[] buf = new byte[8192];
                    int n;
                    while ((n = in.read(buf)) > 0 && bo.size() < 262144) bo.write(buf, 0, n);
                    in.close();
                    out = bo.toString("UTF-8");
                } catch (Exception e) {
                    try { out = new JSONObject().put("error", "Could not check for updates: " + e.getMessage()).toString(); }
                    catch (Exception e2) { out = "{\"error\":\"Could not check for updates\"}"; }
                }
                js("onUpdateInfo(" + JSONObject.quote(out) + ")");
            }}).start();
        }

        @JavascriptInterface
        public void installUpdate(final String url, final String sha256) {
            new Thread(new Runnable() { public void run() {
                File f = updateApk();
                try {
                    if (sha256 == null || sha256.length() != 64) throw new Exception("the release has no checksum");
                    HttpURLConnection c = open(url);
                    long total = c.getContentLength(), got = 0;
                    int last = -1;
                    MessageDigest md = MessageDigest.getInstance("SHA-256");
                    InputStream in = c.getInputStream();
                    OutputStream o = new FileOutputStream(f);
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) {
                        o.write(buf, 0, n);
                        md.update(buf, 0, n);
                        got += n;
                        if (got > 80L * 1024 * 1024) throw new Exception("the file is too large");
                        int pct = total > 0 ? (int) (got * 100 / total) : -1;
                        if (pct / 5 != last / 5) { last = pct; js("onUpdateProgress('Downloading… " + (pct >= 0 ? pct + "%" : (got / 1024) + " KB") + "')"); }
                    }
                    o.close();
                    in.close();
                    if (!hex(md.digest()).equalsIgnoreCase(sha256)) {
                        f.delete();
                        js("onUpdateDone(false, 'The download did not match its checksum. Nothing was installed; try again.')");
                        return;
                    }
                } catch (Exception e) {
                    f.delete();
                    js("onUpdateDone(false, " + JSONObject.quote("Could not download the update: " + e.getMessage()) + ")");
                    return;
                }
                runOnUiThread(new Runnable() { public void run() {
                    if (canInstall()) { startInstaller(); return; }
                    installWaiting = true;              // first time: Android must allow installs from EPS Calc
                    js("onUpdateProgress('Allow \"Install unknown apps\" for AAES, then come back here.')");
                    try {
                        startActivity(new Intent("android.settings.MANAGE_UNKNOWN_APP_SOURCES", Uri.parse("package:" + getPackageName())));
                    } catch (Exception e) {
                        js("onUpdateDone(false, 'Open Settings > Apps > EPS Calc > Install unknown apps, allow it, and try again.')");
                    }
                }});
            }}).start();
        }

        @JavascriptInterface
        public void setDark(final boolean dark) {   // status bar colour follows the app's light / dark look
            runOnUiThread(new Runnable() { public void run() {
                getWindow().setStatusBarColor(dark ? 0xff123f5c : 0xff1b5e86);
                web.setBackgroundColor(dark ? 0xff12171d : 0xffffffff);
            } });
        }

        @JavascriptInterface
        public boolean isNight() {           // the phone's dark theme setting, for Appearance: Auto
            return night();
        }

        @JavascriptInterface
        public void pickFile() {
            runOnUiThread(new Runnable() { public void run() {
                Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                try { startActivityForResult(i, PICK); }
                catch (Exception e) { js("onSaved(false, 'No file picker on this phone')"); }
            }});
        }
    }

    @Override
    protected void onActivityResult(int req, int code, Intent data) {
        Uri uri = (code == RESULT_OK && data != null) ? data.getData() : null;
        if (req == SAVE) {
            if (uri == null) { js("onSaved(false, 'Not saved')"); return; }
            try {
                OutputStream o = getContentResolver().openOutputStream(uri, "wt");
                o.write(pending);
                o.close();
                js("onSaved(true, " + JSONObject.quote(pendingName) + ")");
            } catch (Exception e) {
                js("onSaved(false, " + JSONObject.quote("Not saved: " + e.getMessage()) + ")");
            }
            pending = null;
        } else if (req == PICK && uri != null) {
            try {
                InputStream in = getContentResolver().openInputStream(uri);
                ByteArrayOutputStream bo = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
                in.close();
                js("onPicked(" + JSONObject.quote(bo.toString("UTF-8")) + ")");
            } catch (Exception e) {
                js("onSaved(false, " + JSONObject.quote("Could not open the file: " + e.getMessage()) + ")");
            }
        }
    }
}
