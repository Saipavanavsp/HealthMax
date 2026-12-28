# HealthMax Sync (Android)

`android/` holds the source of **HealthMax Sync**, a small Kotlin app. It reads the patient's own readings from
**Health Connect** and sends them to their HealthMax account with a linked-device key
([my-devices.md](my-devices.md)).

**iPhone users:** there is no iPhone app. Apple does not let a website read Apple Health. In the Health app, use
*your picture → Export All Health Data* and upload `export.zip` on **My Devices**.

## What it does

1. **Link.** In HealthMax, open *My Devices → Link a device*, then scan the QR code in the app or paste the server
   address and key. The key is encrypted with an AES-256-GCM key kept in the **Android Keystore**. It is excluded
   from backups and device transfer.
2. **Allow access.** Read-only Health Connect permissions for heart rate, blood oxygen, blood pressure, respiratory
   rate, body temperature, blood glucose, weight and steps. The app never writes to Health Connect.
3. **Preview, then "Sync now".** Preview shows how many readings of each type would be sent. The first sync reads
   the last 7 days, and later syncs start one hour before the previous sync. Nothing is sent until you press
   **Sync now**.
4. **Sending.** Readings go in batches of 500 to `POST /api/v1/devices/ingest`. Network errors, 429 and 5xx are
   retried 3 times with longer waits. Retries create no duplicates, because the server skips readings it already
   has. Steps are sent as Health Connect hourly totals for complete hours only, so phone and watch steps are not
   counted twice.
5. **Clear errors**, for example: "This key no longer works (the device was unlinked). Link the device again…",
   "Could not reach … Check the internet connection", "Health Connect is not available on this phone".
6. **HTTPS only.** Release builds refuse plain http and use system certificates only. Debug builds also allow
   `http://localhost` / `127.0.0.1`, for `adb reverse`. Redirects are not followed, so the key is never sent to
   another address.
7. **Debug-only fictional data.** Debug builds have a button that sends made-up readings labelled
   `simulated_device`. They are stored and shown as simulated. Release builds hide this button.

## Build and install the debug APK

Needs Android Studio (it includes the JDK and the Android SDK). Health Connect needs Android 9 or later; it is built
into Android 14+, and on older phones you install it from the Play Store.

1. Open the `android/` folder in Android Studio and let it sync. Gradle 8.10.2, AGP 8.7.3 and Kotlin 2.0.21 are
   set in the build files. Studio downloads them and may offer upgrades.
2. **Build → Build APK(s)**, or from a terminal in `android/`: `gradle wrapper` once (Studio does this for you),
   then `./gradlew assembleDebug`. The APK is `android/app/build/outputs/apk/debug/app-debug.apk`.
3. Turn on USB debugging on the phone, then run `adb install -r app/build/outputs/apk/debug/app-debug.apk`.
4. Unit tests: `./gradlew testDebugUnitTest`.

### Use it with HealthMax on your laptop

```powershell
# the frontend runs on http://localhost:3000; make the phone's localhost:3000 reach it over USB
adb reverse tcp:3000 tcp:3000
```

In the laptop browser, go to *My Devices → Link a device* and scan the QR code. The server in the QR code is the
page address, `http://localhost:3000`, which only debug builds accept. Then try *Debug: send fictional SIMULATED
readings*.

### Signing

The debug APK is signed with Android Studio's local debug key. For a release build, make your own key with
`keytool` and keep it outside the repository. `android/.gitignore` ignores `*.jks`, `*.keystore` and
`keystore.properties`. The app is not published to any store.

## What was checked, and what was not

* **Checked:** `LinkInfo.kt`, `Reading.kt`, `ApiClient.kt` and `app/src/test/.../SyncLogicTest.kt` were compiled
  with the Kotlin 2.0.21 compiler, and the 6 unit tests passed. They cover QR parsing, the HTTPS rule, bad keys,
  the simulated label, 500-reading batches with retry, and the clear message for an unlinked key.
* **Not checked:** the Android-only files (`MainActivity.kt`, `HealthReader.kt`, `SecureStore.kt`, the manifest and
  layouts) were **not compiled**, and **no APK was built or run on a phone**. This laptop has no Android SDK, and
  installing it means accepting Google's Android SDK licence, which is the owner's decision. Expect possible small
  build fixes the first time it is opened in Android Studio.
