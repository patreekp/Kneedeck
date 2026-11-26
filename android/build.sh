#!/bin/sh
# Builds android/Kneedeck.apk without Gradle: aapt2 -> javac -> d8 -> zipalign -> apksigner.
# Needs: Android SDK (build-tools 34+, platform android-33), JDK 11+.
# Usage (Git Bash or Linux):  sh android/build.sh      then:  adb install -r android/Kneedeck.apk
# Signing: a local debug key (android/kneedeck-debug.keystore, never committed), or the release key when
# KNEEDECK_KEYSTORE is set (the release workflow does that; see docs/reference/development.md).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
SDK="${ANDROID_HOME:-${LOCALAPPDATA:-$HOME}/Android/Sdk}"
BT="$SDK/build-tools/$(ls "$SDK/build-tools" | sort -V | tail -1)"
JAR="$SDK/platforms/android-33/android.jar"
JAVA_HOME="${KNEEDECK_JDK:-$(dirname "$(dirname "$(command -v javac)")")}"
[ -n "$JAVA_HOME" ] || { echo "Set KNEEDECK_JDK to a JDK 11+ folder"; exit 1; }
JAVA_HOME="$(cygpath -u "$JAVA_HOME" 2>/dev/null || echo "$JAVA_HOME")"
export PATH="$JAVA_HOME/bin:$PATH"
export JAVA_HOME="$(cygpath -w "$JAVA_HOME" 2>/dev/null || echo "$JAVA_HOME")"   # .bat tools want a Windows path
EXT=""; [ -f "$BT/d8.bat" ] && EXT=".bat"
B="$HERE/build"
rm -rf "$B"; mkdir -p "$B/res" "$B/gen" "$B/classes" "$B/dex"

"$BT/aapt2" compile --dir "$HERE/res" -o "$B/res/res.zip"
"$BT/aapt2" link -o "$B/base.apk" -I "$JAR" --manifest "$HERE/AndroidManifest.xml" \
  --java "$B/gen" --min-sdk-version 21 --target-sdk-version 25 "$B/res/res.zip"
javac --release 8 -nowarn -cp "$JAR" -d "$B/classes" $(find "$HERE/src" "$B/gen" -name '*.java')
"$BT/d8$EXT" --min-api 21 --lib "$JAR" --output "$B/dex" $(find "$B/classes" -name '*.class')
( cd "$B/dex" && jar uf "$B/base.apk" classes.dex )
"$BT/zipalign" -f -p 4 "$B/base.apk" "$B/aligned.apk"

if [ -n "$KNEEDECK_KEYSTORE" ]; then
  # release key: KNEEDECK_KEYSTORE (file), KNEEDECK_KEYSTORE_PASS, KNEEDECK_KEY_ALIAS, KNEEDECK_KEY_PASS (optional)
  [ -n "$KNEEDECK_KEYSTORE_PASS" ] || { echo "KNEEDECK_KEYSTORE_PASS is not set"; exit 1; }
  export KNEEDECK_KEY_PASS="${KNEEDECK_KEY_PASS:-$KNEEDECK_KEYSTORE_PASS}"
  "$BT/apksigner$EXT" sign --ks "$KNEEDECK_KEYSTORE" --ks-key-alias "${KNEEDECK_KEY_ALIAS:-kneedeck}" \
    --ks-pass env:KNEEDECK_KEYSTORE_PASS --key-pass env:KNEEDECK_KEY_PASS \
    --out "$HERE/Kneedeck.apk" "$B/aligned.apk"
else
  KS="$HERE/kneedeck-debug.keystore"
  if [ ! -f "$KS" ]; then
    keytool -genkeypair -keystore "$KS" -storepass android -keypass android -alias kneedeck \
      -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Kneedeck debug" >/dev/null 2>&1
  fi
  "$BT/apksigner$EXT" sign --ks "$KS" --ks-pass pass:android --key-pass pass:android \
    --out "$HERE/Kneedeck.apk" "$B/aligned.apk"
fi
"$BT/apksigner$EXT" verify "$HERE/Kneedeck.apk"
ls -la "$HERE/Kneedeck.apk"
