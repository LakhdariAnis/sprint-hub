# ADR 0005 — Phone app: how Anis sees and steers sprint-hub from the phone

Date: 2026-12-22 · Status: proposed

The build does not wait for this decision: Anis asked for a native app on 2026-12-22, and 0.8.0 builds option 4.

## Problem
Finished steps, questions and stopped queues wait until Anis is back at the laptop. Obsidian on the phone (ADR 0002) can
set a verdict in one step file. It cannot list what waits, show the plan, or reach a step chat. Anis wants to read reports
with their pictures and videos, check steps, approve, plan and write to a step chat from the phone, and wants it fast.

## Options
None of these speeds is measured here. 1215 measures the start time and size of the app that is built.

1. **Obsidian only** (the simplest: what 0.5.0 built).
   Syncthing copies the vault, Anis edits the md files in Obsidian.
   - Work: none for hubd or an app. `docs/phone.md` describes it.
   - Can do: read a report with its pictures, approve or ask for changes on one step, edit deadlines and the day file.
   - Can not: one list of what waits, step chats, questions (they are in the repo, not in the vault).
   - Can go wrong: phone and laptop edit the same file, so Syncthing makes a conflict copy. A typo in the frontmatter
     breaks a step file.
2. **A web page from hubd, over Tailscale.**
   The phone's browser opens the screens hubd already has.
   - Work: small screens for the pages, a login. The API is there.
   - Can do: everything the web app does, at once, also permission prompts. No sync, no second copy of the rules.
   - Can not: anything while the laptop sleeps or the phone is offline, not even read a report.
   - Can go wrong: hubd listens on `127.0.0.1` only today. Opening it to a network needs TLS and a token per device
     (HUB-DESIGN → Security), and whoever gets in can start runs. Tailscale is one more app and an account.
3. **A Flutter app that reads the vault.**
   Syncthing copies the files, the app shows them and writes its taps as new signed files (`docs/phone-format.md`).
   - Work: the app, and in hubd the files it reads and writes.
   - Can do: read offline, keep a tap until the laptop is there, one code base if an iPhone ever matters.
   - For it: Flutter is installed, and Anis's IDC app is written in it, so parts can be reused.
   - Against it: the app carries Flutter's own engine, so it is bigger and has more to load at the start. Video and
     watching a folder need plugins, or Kotlin code anyway.
   - Can go wrong: a change arrives with the next sync, not at once. The app needs access to all files on the phone.
4. **A native Android app in Kotlin, with Jetpack Compose, that reads the vault.**
   The same files as option 3.
   - Work: as option 3, with nothing from the IDC app to reuse.
   - Can do: as option 3, on Android only.
   - For it: no engine to load. JSON, pictures, video, folder watching, the signature and the key store are part of
     Android, so Compose is the only library.
   - Against it: a second language and build (Kotlin, Gradle) in this repo, that only this app uses.
   - Can go wrong: the same as option 3.

## Decision
TODO(Anis)
- Do you keep option 4, which 0.8.0 builds, or is one of the others enough?
- Is it fine that a tap arrives with the next sync, and that permission prompts stay on the laptop?
- Is Android only fine?

## Why
TODO(Anis)
- Why does an app beat Obsidian, which already works for approve?
- Why Kotlin and not Flutter, which you already know from the IDC app?
- What does it cost you in upkeep, and what would make you drop it?
