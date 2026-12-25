# The Android app

Shows `phone/state.json` from the vault that Syncthing copies to the phone (`docs/phone-format.md`).

- Needs Java 21 and an Android SDK: `ANDROID_HOME`, or `sdk.dir=<path>` in `local.properties` (not in git).
- Build and check: `./gradlew testDebugUnitTest lintDebug assembleRelease`. APK: `app/build/outputs/apk/release/`.
- The APK for a real phone: `../scripts/release-apk.sh` (own key in `~/.config/sprint-hub/`, see `docs/phone.md`).
- Try it without a phone: `./emulator.sh start`, `app`, `files`, `finger`, `stop`. No window opens.
- It opens only with a finger (`Lock.kt`, `LockPage.kt`, `Secret.kt`): `adb -s emulator-5580 emu finger touch 1`, then
  `emu finger remove`. `screencap` shows black while Android's sheet is up: `adb emu screenrecord screenshot <folder>` does not.
- Only Compose and `activity-compose`: the app has to start fast. No internet permission.
- The app opens on the project used last (`ProjectPage.kt`). Open projects are tabs on top. A project shows all its sprints as panels, old reports inside them (`Sprints.kt`).
  + (`ListPage.kt`) is a tile for each project, those that need him first (`Waiting.kt`, the same list gives the dots), with the plan and the settings.
  `Tabs.kt` knows which project opens, where back goes and who gets a dot; `Strips.kt` what stands above the steps.
- Moves: times and the curve are in `Motion.kt`. Compose ends them at once when Android's animations are off; what loops or
  follows a finger (breathing mark, back gesture) asks `ValueAnimator.areAnimatorsEnabled()`.
- The look: colours come from `theme` in `state.json` (`Theme.kt`), the parts are in `Look.kt` and `Marks.kt`, the bars in
  `Frame.kt`. Every part on one page: install the debug build and start `PartsActivity` (its manifest says how).
- A chat without a step: the field at the bottom of a project page, or *+ chat* on the + page (`NewChatPage.kt`, `TalkPage.kt`,
  `Talk.kt`). `MessageField.kt` is the field of every page.
- *Test* in a report (`TestPart.kt`) asks the laptop for its screen and hands the link to AVNC; the line on every page turns it off.
- A question is answered on the project page. *Tomorrow* (on the + page) sets the goals: one tap on a step. A deadline and a project taken out are sent 5 seconds later, with Undo.
- A tap on a step opens its plan, its chat or its report, whichever fits. `Markdown.kt` reads only what reports use; other markdown stays text.
