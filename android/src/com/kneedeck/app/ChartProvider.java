package com.kneedeck.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;

/**
 * Serves the charts downloaded into cache/charts as content:// URIs, for our viewer and for "Open with…"
 * (other PDF apps often ignore a new http link while open; with a local file they always load the right one).
 */
public class ChartProvider extends ContentProvider {
    static final String AUTHORITY = "com.kneedeck.app.charts";

    static File dir(android.content.Context c) { return new File(c.getCacheDir(), "charts"); }

    static Uri uriFor(String name) { return Uri.parse("content://" + AUTHORITY + "/" + Uri.encode(name)); }

    File fileFor(Uri uri) throws FileNotFoundException {
        File d = dir(getContext());
        File f = new File(d, uri.getLastPathSegment());
        try {
            if (!f.getCanonicalPath().startsWith(d.getCanonicalPath() + File.separator)) throw new FileNotFoundException();
        } catch (IOException e) {
            throw new FileNotFoundException();
        }
        if (!f.isFile()) throw new FileNotFoundException(f.getName());
        return f;
    }

    @Override public boolean onCreate() { return true; }

    @Override public String getType(Uri uri) { return "application/pdf"; }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        return ParcelFileDescriptor.open(fileFor(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] proj, String sel, String[] args, String sort) {
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        try {
            File f = fileFor(uri);
            c.addRow(new Object[]{f.getName(), f.length()});
        } catch (FileNotFoundException ignored) { }
        return c;
    }

    @Override public Uri insert(Uri uri, ContentValues v) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String s, String[] a) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri, ContentValues v, String s, String[] a) { throw new UnsupportedOperationException(); }
}
