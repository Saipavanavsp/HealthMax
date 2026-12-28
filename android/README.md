# HealthMax Sync (Android)

A Kotlin app that reads Health Connect (read-only) and sends readings to your own HealthMax account with a
linked-device key. For how it works, building the debug APK, installing it and what was tested, see
[../docs/android-sync.md](../docs/android-sync.md).

Quick start: open this folder in Android Studio, then **Build → Build APK(s)** and run
`adb install -r app/build/outputs/apk/debug/app-debug.apk`.

iPhone: there is no iPhone app. Upload the Apple Health export on **My Devices** instead.
