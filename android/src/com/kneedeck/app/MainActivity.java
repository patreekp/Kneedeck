package com.kneedeck.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.DhcpInfo;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Kneedeck shell: a full-screen WebView on a Kneedeck server (the PC of the simulator or a home server).
 * The server is found on the LAN (UDP broadcast "KNEEDECK?" on port 47520) or typed by hand.
 * Charts open in ChartActivity (our own viewer, see why there).
 */
public class MainActivity extends Activity {
    static final int DISCOVERY_PORT = 47520;
    static final byte[] QUERY = "KNEEDECK?".getBytes(StandardCharsets.US_ASCII);

    static final int REQ_FILE = 41;

    WebView web;
    SharedPreferences prefs;
    ValueCallback<Uri[]> fileCb;

    /** Tiny i18n for the few native strings: English, or Italian on an Italian tablet. */
    static String tr(String en, String it) {
        return "it".equals(Locale.getDefault().getLanguage()) ? it : en;
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().setStatusBarColor(Color.parseColor("#0d1117"));
        getWindow().setNavigationBarColor(Color.parseColor("#0d1117"));
        prefs = getSharedPreferences("kneedeck", MODE_PRIVATE);

        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0d1117"));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setTextZoom(100);
        s.setSupportZoom(false);
        web.addJavascriptInterface(new Bridge(), "KneedeckApp");
        web.setWebChromeClient(new WebChromeClient() {
            /** <input type="file"> (uploads and PDF import in /config): the plain WebChromeClient ignores it. */
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = cb;
                Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
                pick.addCategory(Intent.CATEGORY_OPENABLE);
                String mime = "*/*";                    // accept=".pdf,application/pdf": use the MIME type if one is given
                for (String t : params.getAcceptTypes()) if (t != null && t.contains("/")) { mime = t; break; }
                pick.setType(mime);
                if (params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                try {
                    startActivityForResult(Intent.createChooser(pick, null), REQ_FILE);
                } catch (Exception e) {
                    fileCb = null;
                    Toast.makeText(MainActivity.this, tr("No file manager found", "Nessun gestore file trovato"), Toast.LENGTH_LONG).show();
                    return false;
                }
                return true;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, String url) {
                if (url.contains("/charts/file/") || url.endsWith("/source")) { openPdf(url); return true; }
                return false;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) showError(String.valueOf(err.getDescription()));
            }
        });
        setContentView(web);
        if (state != null) web.restoreState(state);
        else if (server() != null) web.loadUrl(server());
        else findServer(true);
    }

    @Override
    protected void onActivityResult(int req, int result, Intent data) {
        if (req != REQ_FILE || fileCb == null) { super.onActivityResult(req, result, data); return; }
        Uri[] uris = null;
        if (result == RESULT_OK && data != null) {
            if (data.getClipData() != null) {
                uris = new Uri[data.getClipData().getItemCount()];
                for (int i = 0; i < uris.length; i++) uris[i] = data.getClipData().getItemAt(i).getUri();
            } else if (data.getData() != null) {
                uris = new Uri[] {data.getData()};
            }
        }
        fileCb.onReceiveValue(uris);   // null = cancelled: the page must always get an answer
        fileCb = null;
    }

    String server() { return prefs.getString("server", null); }

    void useServer(String url) {
        if (!url.startsWith("http")) url = "http://" + url;
        if (!url.endsWith("/")) url += "/";
        prefs.edit().putString("server", url).apply();
        web.loadUrl(url);
    }

    // ------------------------------------------------------------------ LAN discovery
    /** Broadcast the query and collect the answers for 1.5 s: "http://ip:port/" -> "name (version)". */
    Map<String, String> discover() {
        Map<String, String> found = new LinkedHashMap<>();
        try (DatagramSocket sock = new DatagramSocket()) {
            sock.setBroadcast(true);
            sock.setSoTimeout(300);
            List<InetAddress> targets = new ArrayList<>();
            targets.add(InetAddress.getByName("255.255.255.255"));
            InetAddress subnet = subnetBroadcast();
            if (subnet != null) targets.add(subnet);
            for (InetAddress t : targets) sock.send(new DatagramPacket(QUERY, QUERY.length, t, DISCOVERY_PORT));
            long end = System.currentTimeMillis() + 1500;
            byte[] buf = new byte[512];
            while (System.currentTimeMillis() < end) {
                DatagramPacket p = new DatagramPacket(buf, buf.length);
                try { sock.receive(p); } catch (SocketTimeoutException e) { continue; }
                try {
                    JSONObject j = new JSONObject(new String(p.getData(), 0, p.getLength(), StandardCharsets.UTF_8));
                    if (!"kneedeck".equals(j.optString("app"))) continue;
                    String url = "http://" + p.getAddress().getHostAddress() + ":" + j.optInt("port", 7520) + "/";
                    found.put(url, j.optString("name", "?") + " · " + url.replace("http://", "").replace("/", "")
                            + " · v" + j.optString("version", "?"));
                } catch (Exception ignored) { }
            }
        } catch (IOException ignored) { }
        return found;
    }

    InetAddress subnetBroadcast() {
        try {
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            DhcpInfo d = wm == null ? null : wm.getDhcpInfo();
            if (d == null || d.ipAddress == 0) return null;
            int b = (d.ipAddress & d.netmask) | ~d.netmask;
            byte[] q = new byte[4];
            for (int k = 0; k < 4; k++) q[k] = (byte) ((b >> (k * 8)) & 0xff);
            return InetAddress.getByAddress(q);
        } catch (Exception e) {
            return null;
        }
    }

    /** Search the LAN; on first start a single server is used directly, otherwise the user picks. */
    @SuppressWarnings("deprecation")
    void findServer(final boolean autoPickSingle) {
        final ProgressDialog wait = ProgressDialog.show(this, null, tr("Looking for Kneedeck on the network…", "Cerco Kneedeck in rete…"), true);
        new Thread(() -> {
            final Map<String, String> found = discover();
            runOnUiThread(() -> {
                wait.dismiss();
                if (autoPickSingle && found.size() == 1) {
                    String url = found.keySet().iterator().next();
                    Toast.makeText(this, tr("Connected to ", "Collegato a ") + found.get(url), Toast.LENGTH_LONG).show();
                    useServer(url);
                    return;
                }
                chooseServer(found);
            });
        }).start();
    }

    void chooseServer(final Map<String, String> found) {
        final List<String> urls = new ArrayList<>(found.keySet());
        List<String> labels = new ArrayList<>(found.values());
        labels.add(tr("Type the address…", "Scrivi l'indirizzo…"));
        labels.add(tr("Search again", "Cerca di nuovo"));
        new AlertDialog.Builder(this)
                .setTitle(found.isEmpty() ? tr("No Kneedeck server found", "Nessun server Kneedeck trovato")
                                          : tr("Kneedeck servers on this network", "Server Kneedeck in questa rete"))
                .setItems(labels.toArray(new String[0]), (d, i) -> {
                    if (i < urls.size()) useServer(urls.get(i));
                    else if (i == urls.size()) askServer();
                    else findServer(false);
                })
                .setNegativeButton(tr("Cancel", "Annulla"), (d, w) -> { if (server() == null) showError(""); })
                .show();
    }

    void askServer() {
        final EditText in = new EditText(this);
        in.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        in.setText(server() != null ? server() : "http://");
        in.setSelectAllOnFocus(server() != null);
        new AlertDialog.Builder(this)
                .setTitle(tr("Kneedeck server address", "Indirizzo del server Kneedeck"))
                .setMessage(tr("Shown in the server's configuration page, e.g. http://192.168.1.20:7520/",
                               "Lo trovi nella pagina di configurazione del server, es. http://192.168.1.20:7520/"))
                .setView(in)
                .setPositiveButton(tr("Save", "Salva"), (d, w) -> useServer(in.getText().toString().trim()))
                .setNegativeButton(tr("Cancel", "Annulla"), null)
                .show();
    }

    // ------------------------------------------------------------------ charts
    /** Downloads the chart into cache/charts, then opens the local copy in our viewer. */
    void openPdf(final String url) {
        new Thread(() -> {
            try {
                String name = Uri.parse(url).getLastPathSegment();
                if (name == null || name.isEmpty()) name = "chart";
                name = name.replaceAll("[^A-Za-z0-9 ._()\\-]", "_");
                if (!name.toLowerCase(Locale.ROOT).endsWith(".pdf")) name += ".pdf";
                File dir = ChartProvider.dir(this);
                if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("cannot create " + dir);
                File tmp = new File(dir, name + ".part"), out = new File(dir, name);
                HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(8000);
                c.setReadTimeout(20000);
                c.setUseCaches(false);
                if (c.getResponseCode() != 200) throw new IOException("server answered " + c.getResponseCode());
                try (InputStream in = c.getInputStream(); FileOutputStream fo = new FileOutputStream(tmp)) {
                    byte[] buf = new byte[16384];
                    for (int n; (n = in.read(buf)) > 0; ) fo.write(buf, 0, n);
                } finally {
                    c.disconnect();
                }
                if (out.exists() && !out.delete()) throw new IOException("cannot replace " + out);
                if (!tmp.renameTo(out)) throw new IOException("cannot save " + out);
                final String file = name;
                runOnUiThread(() -> startActivity(new Intent(this, ChartActivity.class).putExtra(ChartActivity.EXTRA_FILE, file)));
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(this, tr("Cannot download the chart: ", "Impossibile scaricare la carta: ")
                        + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    void showError(String why) {
        String srv = server() == null ? "" : server();
        String html = "<html><body style='background:#0d1117;color:#e6edf3;font-family:sans-serif;padding:40px'>"
                + "<h2>" + tr("Cannot reach the Kneedeck server", "Non raggiungo il server Kneedeck") + "</h2>"
                + "<p style='color:#8b98a5'>" + srv + "<br>" + why.replace("<", "&lt;") + "</p>"
                + "<p style='color:#8b98a5'>" + tr("Is Kneedeck running on the PC or server, and is the tablet on the same Wi-Fi?",
                                                   "Kneedeck è acceso sul PC o sul server, e il tablet è sulla stessa Wi-Fi?") + "</p>"
                + "<button style='font-size:20px;padding:14px 24px;margin-right:12px;border-radius:8px;border:0;background:#1f6feb;color:#fff' onclick='KneedeckApp.retry()'>"
                + tr("Retry", "Riprova") + "</button>"
                + "<button style='font-size:20px;padding:14px 24px;border-radius:8px;border:1px solid #3a4552;background:#1c232c;color:#e6edf3' onclick='KneedeckApp.changeServer()'>"
                + tr("Find server", "Cerca server") + "</button>"
                + "</body></html>";
        web.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    /** Hide the navigation bar (swipe from the edge to show it); the status bar stays for time and battery. */
    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) {
            getWindow().getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    class Bridge {
        @JavascriptInterface public void openPdf(final String url) { runOnUiThread(() -> MainActivity.this.openPdf(url)); }
        @JavascriptInterface public void changeServer() { runOnUiThread(() -> findServer(false)); }
        @JavascriptInterface public void retry() { runOnUiThread(() -> { if (server() != null) web.loadUrl(server()); else findServer(false); }); }
    }
}
