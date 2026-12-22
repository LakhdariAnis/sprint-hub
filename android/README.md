# The Android app

Shows `phone/state.json` from the vault that Syncthing copies to the phone (`docs/phone-format.md`).

- Needs Java 21 and an Android SDK: `ANDROID_HOME`, or `sdk.dir=<path>` in `local.properties` (not in git).
- Build and check: `./gradlew testDebugUnitTest lintDebug assembleRelease`. APK: `app/build/outputs/apk/release/`.
- Try it without a phone: `./emulator.sh start`, `app`, `files`, `stop`. No window opens.
- Only Compose and `activity-compose`: the app has to start fast. No internet permission.
- The app opens on Projects until Now has something to show.
