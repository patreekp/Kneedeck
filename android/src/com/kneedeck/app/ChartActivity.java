package com.kneedeck.app;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.pdf.PdfRenderer;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.util.TypedValue;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;

/**
 * Chart viewer inside the Kneedeck app.
 * Why our own viewer: some old ROMs report a wrong xdpi (e.g. 680 instead of ~149 on a Galaxy Tab 3), so Android's
 * pinch threshold (27 mm) becomes ~724 px and pinch only works with two hands in other PDF apps. Here the pinch
 * is ours: it starts as soon as two fingers are down.
 * Rendering: PdfRenderer (Android 5+). A base bitmap (longest side 2048 px) for fast zooming, plus a sharp
 * screen-sized bitmap re-rendered for the visible area when the gesture stops. Dark mode = colour inversion.
 */
public class ChartActivity extends Activity {
    static final String EXTRA_FILE = "file";

    SharedPreferences prefs;
    ChartView view;
    TextView title, pageLabel, darkBtn;
    HandlerThread renderThread;
    Handler render;                      // all PdfRenderer calls run on this thread (it is not thread-safe)
    final Handler ui = new Handler(Looper.getMainLooper());
    PdfRenderer pdf;
    ParcelFileDescriptor fd;
    int page = 0, pages = 0;
    String fileName;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().setStatusBarColor(Color.BLACK);
        getWindow().setNavigationBarColor(Color.BLACK);
        prefs = getSharedPreferences("kneedeck", MODE_PRIVATE);
        fileName = getIntent().getStringExtra(EXTRA_FILE);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        view = new ChartView(this);
        view.dark = prefs.getBoolean("chartDark", true);
        root.addView(view, new FrameLayout.LayoutParams(-1, -1));

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBackgroundColor(0xcc0d1117);
        int p = dp(6);
        bar.setPadding(p, p, p, p);
        bar.addView(button(MainActivity.tr("✕ Close", "✕ Chiudi"), v -> finish()));
        title = text(fileName == null ? "" : fileName.replaceAll("\\.pdf$", "").replace('_', ' '), 16, 0xffe6edf3);
        title.setSingleLine(true);
        bar.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        bar.addView(button("◀", v -> showPage(page - 1)));
        pageLabel = text("", 15, 0xff8b98a5);
        pageLabel.setPadding(dp(8), 0, dp(8), 0);
        bar.addView(pageLabel);
        bar.addView(button("▶", v -> showPage(page + 1)));
        darkBtn = button("", v -> {
            view.dark = !view.dark;
            prefs.edit().putBoolean("chartDark", view.dark).apply();
            updateDarkLabel();
            view.invalidate();
        });
        updateDarkLabel();
        bar.addView(darkBtn);
        bar.addView(button(MainActivity.tr("Fit", "Adatta"), v -> view.fit()));
        bar.addView(button(MainActivity.tr("Open with…", "Apri con…"), v -> openWith()));
        root.addView(bar, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));
        setContentView(root);

        renderThread = new HandlerThread("pdf");
        renderThread.start();
        render = new Handler(renderThread.getLooper());
        render.post(() -> {
            try {
                File f = new File(ChartProvider.dir(this), fileName);
                fd = ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
                pdf = new PdfRenderer(fd);
                pages = pdf.getPageCount();
                ui.post(() -> showPage(0));
            } catch (Exception e) {
                ui.post(() -> { toast(MainActivity.tr("Cannot open the chart: ", "Impossibile aprire la carta: ") + e.getMessage()); finish(); });
            }
        });
    }

    void updateDarkLabel() { darkBtn.setText(view.dark ? MainActivity.tr("☀ Light", "☀ Chiara") : MainActivity.tr("☾ Dark", "☾ Scura")); }

    void showPage(int n) {
        if (pdf == null || n < 0 || n >= pages) return;
        page = n;
        pageLabel.setText((n + 1) + "/" + pages);
        final int target = n;
        render.post(() -> {
            try (PdfRenderer.Page pg = pdf.openPage(target)) {
                int pw = pg.getWidth(), ph = pg.getHeight();
                float sb = 2048f / Math.max(pw, ph);
                Bitmap b = Bitmap.createBitmap(Math.round(pw * sb), Math.round(ph * sb), Bitmap.Config.ARGB_8888);
                b.eraseColor(Color.WHITE);
                pg.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                ui.post(() -> view.setPage(target, pw, ph, b, sb));
            } catch (Exception e) {
                ui.post(() -> toast("Cannot render page: " + e.getMessage()));
            }
        });
    }

    /** Sharp bitmap of exactly what is on screen, for the current zoom (called when the gesture stops). */
    void renderDetail(final int pageNo, final float s, final float tx, final float ty, final int w, final int h) {
        render.removeCallbacksAndMessages("detail");
        render.postAtTime(() -> {
            if (pdf == null) return;
            try (PdfRenderer.Page pg = pdf.openPage(pageNo)) {
                Bitmap b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                b.eraseColor(Color.WHITE);
                Matrix m = new Matrix();
                m.postScale(s, s);
                m.postTranslate(tx, ty);
                pg.render(b, null, m, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                ui.post(() -> view.setDetail(pageNo, s, tx, ty, b));
            } catch (Exception ignored) { }
        }, "detail", android.os.SystemClock.uptimeMillis() + 150);
    }

    /** Hand the chart to another PDF app chosen by the user. */
    void openWith() {
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(ChartProvider.uriFor(fileName), "application/pdf");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try { startActivity(Intent.createChooser(i, MainActivity.tr("Open with", "Apri con"))); }
        catch (ActivityNotFoundException e) { toast(MainActivity.tr("No PDF app installed", "Nessuna app PDF installata")); }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        render.post(() -> {
            try { if (pdf != null) pdf.close(); if (fd != null) fd.close(); } catch (Exception ignored) { }
            pdf = null;
            renderThread.quitSafely();
        });
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
    }

    int dp(int v) { return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics())); }

    TextView text(String s, int sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setPadding(dp(10), 0, dp(10), 0);
        return t;
    }

    TextView button(String s, View.OnClickListener l) {
        TextView t = text(s, 16, 0xffe6edf3);
        t.setPadding(dp(14), dp(10), dp(14), dp(10));
        t.setBackgroundColor(0xff1c232c);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        lp.setMargins(dp(3), 0, dp(3), 0);
        t.setLayoutParams(lp);
        t.setOnClickListener(l);
        return t;
    }

    void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }

    // ------------------------------------------------------------------ the zoomable page
    class ChartView extends View {
        boolean dark;
        Bitmap base, detail;
        int pageNo = -1;
        float pw, ph, baseScale;          // page size in PDF points; base bitmap pixels per point
        float s, tx, ty;                  // view: pixels per point, page origin on screen
        float dS, dTx, dTy;               // view the detail bitmap was rendered for
        float fitS;
        // gesture state
        int mode;                         // 0 none, 1 pan, 2 zoom
        float lastX, lastY, startDist, startS, lastFx, lastFy;
        final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
        final ColorFilter invert = new ColorFilter();
        final GestureDetector taps;

        ChartView(Context c) {
            super(c);
            taps = new GestureDetector(c, new GestureDetector.SimpleOnGestureListener() {
                @Override public boolean onDoubleTap(MotionEvent e) {
                    float target = s < fitS * 1.5f ? fitS * 3f : fitS;
                    zoomAround(target, e.getX(), e.getY());
                    return true;
                }
            });
        }

        void setPage(int n, float w, float h, Bitmap b, float sb) {
            if (base != null) base.recycle();
            if (detail != null) { detail.recycle(); detail = null; }
            pageNo = n; pw = w; ph = h; base = b; baseScale = sb;
            fit();
        }

        void setDetail(int n, float ds, float dx, float dy, Bitmap b) {
            if (n != pageNo) { b.recycle(); return; }
            if (detail != null) detail.recycle();
            detail = b; dS = ds; dTx = dx; dTy = dy;
            invalidate();
        }

        void fit() {
            if (base == null || getWidth() == 0) return;
            fitS = Math.min(getWidth() / pw, getHeight() / ph);
            s = fitS;
            tx = (getWidth() - pw * s) / 2;
            ty = (getHeight() - ph * s) / 2;
            changed();
        }

        @Override protected void onSizeChanged(int w, int h, int ow, int oh) { fit(); }

        void clamp() {
            float w = pw * s, h = ph * s;
            tx = w <= getWidth() ? (getWidth() - w) / 2 : Math.min(0, Math.max(getWidth() - w, tx));
            ty = h <= getHeight() ? (getHeight() - h) / 2 : Math.min(0, Math.max(getHeight() - h, ty));
        }

        void zoomAround(float newS, float fx, float fy) {
            newS = Math.max(fitS, Math.min(fitS * 12, newS));
            float px = (fx - tx) / s, py = (fy - ty) / s;   // page point under the fingers stays there
            s = newS;
            tx = fx - px * s;
            ty = fy - py * s;
            changed();
        }

        void changed() {
            clamp();
            invalidate();
            if (base != null && mode == 0 && s > baseScale * 0.95f)
                renderDetail(pageNo, s, tx, ty, getWidth(), getHeight());
        }

        @Override
        protected void onDraw(Canvas c) {
            c.drawColor(dark ? Color.BLACK : 0xff2b2f36);
            if (base == null) return;
            paint.setColorFilter(dark ? invert.filter : null);
            if (detail != null && dS == s && dTx == tx && dTy == ty) {
                c.drawBitmap(detail, 0, 0, paint);
                return;
            }
            c.save();
            c.translate(tx, ty);
            c.scale(s / baseScale, s / baseScale);
            c.drawBitmap(base, 0, 0, paint);
            c.restore();
        }

        float dist(MotionEvent e) { return (float) Math.hypot(e.getX(0) - e.getX(1), e.getY(0) - e.getY(1)); }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            taps.onTouchEvent(e);
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    mode = 1; lastX = e.getX(); lastY = e.getY();
                    break;
                case MotionEvent.ACTION_POINTER_DOWN:
                    if (e.getPointerCount() >= 2) {
                        mode = 2;
                        startDist = Math.max(1f, dist(e));
                        startS = s;
                        lastFx = (e.getX(0) + e.getX(1)) / 2;
                        lastFy = (e.getY(0) + e.getY(1)) / 2;
                    }
                    break;
                case MotionEvent.ACTION_MOVE:
                    if (mode == 2 && e.getPointerCount() >= 2) {
                        float fx = (e.getX(0) + e.getX(1)) / 2, fy = (e.getY(0) + e.getY(1)) / 2;
                        tx += fx - lastFx; ty += fy - lastFy;           // two-finger pan
                        lastFx = fx; lastFy = fy;
                        zoomAround(startS * dist(e) / startDist, fx, fy);
                    } else if (mode == 1) {
                        tx += e.getX() - lastX; ty += e.getY() - lastY;
                        lastX = e.getX(); lastY = e.getY();
                        changed();
                    }
                    break;
                case MotionEvent.ACTION_POINTER_UP:
                    if (e.getPointerCount() - 1 < 2) {             // back to one finger: keep panning with it
                        int keep = e.getActionIndex() == 0 ? 1 : 0;
                        mode = 1; lastX = e.getX(keep); lastY = e.getY(keep);
                    } else {                                     // still 2+: restart the pinch with the new pair
                        startDist = Math.max(1f, dist(e)); startS = s;
                    }
                    break;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    mode = 0;
                    changed();                                   // gesture over: render the sharp version
                    break;
            }
            return true;
        }
    }

    /** White page -> black, black lines -> white (like the dark theme of most PDF apps). */
    static class ColorFilter {
        final ColorMatrixColorFilter filter = new ColorMatrixColorFilter(new ColorMatrix(new float[]{
                -1, 0, 0, 0, 255,
                0, -1, 0, 0, 255,
                0, 0, -1, 0, 255,
                0, 0, 0, 1, 0}));
    }
}
