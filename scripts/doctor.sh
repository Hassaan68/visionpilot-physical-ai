#!/usr/bin/env bash
set -euo pipefail

echo "=== VisionPilot Environment Doctor (macOS / Linux) ==="
MISSING=0

check_cmd() {
  local name="$1"
  local required="$2"
  local hint="$3"
  if command -v "$name" >/dev/null 2>&1; then
    printf "  [OK]   %-12s %s\n" "$name" "$(command -v "$name")"
  else
    if [ "$required" = "required" ]; then
      printf "  [MISS] %-12s %s\n" "$name" "$hint"
      MISSING=1
    else
      printf "  [OPT]  %-12s %s\n" "$name" "$hint"
    fi
  fi
}

check_cmd python3 required "Install Python 3.12 (brew install python@3.12)"
check_cmd uv required "Install uv (brew install uv)"
check_cmd node required "Install Node.js 20+ (brew install node)"
check_cmd npm required "Installed with Node.js"
check_cmd docker optional "Install Docker Desktop for containerized runs"
check_cmd adb optional "Install Android SDK platform-tools for physical phone install"

echo ""
echo "=== Python 3.12 Check ==="
if uv python find 3.12 >/dev/null 2>&1; then
  echo "  [OK]   Python 3.12 found: $(uv python find 3.12)"
else
  echo "  [MISS] Python 3.12 not found. Run: uv python install 3.12"
  MISSING=1
fi

echo ""
echo "=== Android Build Toolchain Check ==="
JAVA_BIN=""
if [ -n "${JAVA_HOME:-}" ] && [ -x "${JAVA_HOME}/bin/java" ]; then
  JAVA_BIN="${JAVA_HOME}/bin/java"
elif [ -x "/Applications/Android Studio.app/Contents/jbr/Contents/Home/bin/java" ]; then
  JAVA_BIN="/Applications/Android Studio.app/Contents/jbr/Contents/Home/bin/java"
elif command -v java >/dev/null 2>&1 && java -version >/dev/null 2>&1; then
  JAVA_BIN="$(command -v java)"
fi

if [ -n "$JAVA_BIN" ]; then
  echo "  [OK]   JDK detected: $JAVA_BIN"
else
  echo "  [WARN] JDK 17/21 not found (required for make android-build; install Android Studio or brew install openjdk@21)"
fi

SDK_DIR="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
if [ -d "$SDK_DIR/platforms" ]; then
  echo "  [OK]   Android SDK detected: $SDK_DIR"
  if [ -d "$SDK_DIR/platforms/android-35" ]; then
    echo "  [OK]   Android API 35 platform installed"
  else
    echo "  [WARN] Android API 35 platform missing (install via Android Studio SDK Manager)"
  fi
else
  echo "  [WARN] Android SDK not found at $SDK_DIR (required for make android-build)"
fi

echo ""
if [ "$MISSING" -ne 0 ]; then
  echo "Doctor found missing REQUIRED tools. Install them and re-run 'make doctor'."
  exit 1
fi
echo "Doctor check complete: all core prerequisites satisfied."
