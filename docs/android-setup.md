# Physical Android Device Setup & Verification Procedure

> **Honest Validation Note**: Automated CI and local verification suites validate VisionPilot using the protocol-compliant simulated camera adapter and Android JVM unit tests/APK builds. Physical smartphone hardware validation requires connecting a real Android device over local Wi-Fi following the procedure below.

## Prerequisites (macOS)

1. **Android Studio** (or JDK 17/21 + Android SDK API 35 + `platform-tools`/`adb`).
2. **Android Smartphone** running Android 8.0 (API 26) or newer with **USB Debugging** enabled.
3. Mac and Android phone connected to the **same trusted local Wi-Fi network**.

## Step 1: Build & Install the Android App

```bash
# Verify JDK, Android SDK, and adb
make doctor

# Run Android unit tests and compile debug APK
make android-build

# Connect phone via USB and install APK
make android-install
```

The built APK is located at `apps/android/app/build/outputs/apk/debug/app-debug.apk`.

## Step 2: Configure Pairing Credentials

Create `.env` from `.env.example` and set a strong random pairing token:

```bash
cp .env.example .env
# Edit .env and set VISIONPILOT_PAIRING_TOKEN to a strong secret
```

## Step 3: Start Backend in Explicit LAN Mode

```bash
make run-hardware
```

This prints your Mac's LAN WebSocket URL (for example `ws://192.168.1.42:8000/ws/devices`).

In a second terminal, start the web dashboard:

```bash
npm --prefix apps/web run dev
```

## Step 4: Pair and Verify on the Phone

1. Open **VisionPilot Camera** on the Android smartphone.
2. Grant **Camera** permission when prompted (live preview becomes visible immediately).
3. Enter the LAN WebSocket URL (e.g., `ws://192.168.1.42:8000/ws/devices`) and your `VISIONPILOT_PAIRING_TOKEN`.
4. Toggle **Allow Remote Camera Control** ON (explicit consent).
5. Tap **Connect**.
6. In the web dashboard at `http://127.0.0.1:3000`:
   - Confirm the top banner switches to **Physical Device Mode** (or **Mixed Mode** if simulated devices are also active).
   - Inspect reported hardware capabilities (actual CameraX exposure range, zoom limits, torch support).
   - Run an experiment against the real phone and inspect captured images, EV adjustments, and report exports.
7. To stop at any time, tap **Stop & Disconnect** on the phone, toggle consent OFF, or background the app (which automatically disconnects the WebSocket session).

## Known Hardware Limitations

- Exposure compensation step sizes, ranges, and torch availability vary widely across Android OEMs; CameraX reports actual device ranges and rejects unsupported requests.
- Smartphones do not expose hardware shutter genlock over CameraX; multi-device capture records software dispatch and clock receipt uncertainty (`sync_uncertainty_ms`).
- CameraX does not expose per-channel manual white balance gains; cross-device colour comparison measures relative consistency rather than absolute hardware colour calibration.
