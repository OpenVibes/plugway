#!/usr/bin/env bash
# Build the Plugway Android app.
#   ./build.sh test      JVM unit tests
#   ./build.sh debug     debug APK (test hooks on)  -> dist/Plugway-<ver>-debug.apk
#   ./build.sh release   tests + signed release APK -> dist/Plugway-<ver>.apk
# Reads JAVA_HOME (JDK 21), ANDROID_HOME and GRADLE from the environment, with the defaults below.
set -euo pipefail
cd "$(dirname "$0")"
export JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@21}"
[ -x "$JAVA_HOME/bin/java" ] || export JAVA_HOME="$HOME/.local/opt/jdk-21"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
[ -d "$ANDROID_HOME" ] || export ANDROID_HOME="$HOME/Android/Sdk"
export ANDROID_SDK_ROOT="$ANDROID_HOME"          # AGP reads the SDK from the environment: no local.properties with a home path
export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$HOME/.gradle}"
GRADLE="${GRADLE:-$HOME/.local/opt/gradle-8.11.1/bin/gradle}"
VERSION=$(sed -n 's/.*versionName = "\(.*\)"/\1/p' app/build.gradle.kts)
mkdir -p dist
case "${1:-}" in
  test)    "$GRADLE" --no-daemon -q :app:testDebugUnitTest && echo "unit tests passed" ;;
  debug)   "$GRADLE" --no-daemon -q :app:assembleDebug
           cp app/build/outputs/apk/debug/app-debug.apk "dist/Plugway-$VERSION-debug.apk"
           echo "dist/Plugway-$VERSION-debug.apk" ;;
  release) [ -f keystore/keystore.properties ] || { echo "missing keystore/keystore.properties: run ./make-key.sh"; exit 1; }
           "$GRADLE" --no-daemon -q :app:testDebugUnitTest :app:assembleRelease
           cp app/build/outputs/apk/release/app-release.apk "dist/Plugway-$VERSION.apk"
           "$ANDROID_HOME/build-tools/35.0.0/apksigner" verify "dist/Plugway-$VERSION.apk"
           echo "dist/Plugway-$VERSION.apk" ;;
  *) echo "usage: $0 test|debug|release"; exit 2 ;;
esac
