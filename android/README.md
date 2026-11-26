# Android app (optional)

A small shell around the Kneedeck web client for Android tablets, old ones included (Android 5+):
full-screen WebView, screen kept on, our own PDF chart viewer (pinch that works on ROMs with a wrong xdpi),
and LAN discovery of the Kneedeck server (UDP broadcast "KNEEDECK?" on port 47520).

Package id `com.kneedeck.app`: it installs next to any other app.

## Build

    sh android/build.sh        # Git Bash on Windows, or Linux; needs the Android SDK and a JDK 11+

Output: `android/Kneedeck.apk`, signed with a local **debug** key (`android/kneedeck-debug.keystore`,
never committed). Releases will be signed with a private release key, kept outside the repository.

Icons: `python packaging/make_icon.py` writes `res/mipmap-*/ic_launcher.png`.
