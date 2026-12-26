# Put sprint-hub on your phone

The app shows what needs you and what runs, and you approve, answer, plan and write to step chats from it.
Syncthing copies the vault `~/Hub` between laptop and phone, from device to device: no cloud, no server.
Plan about 30 minutes. Commands run on the laptop, in `~/Projects/sprint-hub`.

**The app is on the phone already?** Only [the update](#5-build-the-app-and-install-it), [the fingerprint](#the-app-opens-only-with-a-fingerprint), [the notifications](#9-notifications) and [the test on the laptop's screen](#10-try-a-step-on-the-laptops-screen) are new.

**Know this first**

- **The laptop must be awake.** While it sleeps, nothing syncs and nothing you tap is done. Nothing is lost.
- **Away from home**, Syncthing on the phone must be allowed to use mobile data (step 2).
- **Lost phone:** see [the last part](#lost-phone).

## 1. Syncthing on the laptop

```bash
sudo pacman -S --needed syncthing
systemctl --user enable --now syncthing
uv run hubd doctor --fix     # writes ~/Hub/.stignore
```

Open <http://127.0.0.1:8384> and set a password: Actions → Settings → GUI. Leave the address on `127.0.0.1`.

## 2. Syncthing on the phone

Install **Syncthing-Fork**: [its page on F-Droid](https://f-droid.org/en/packages/com.github.catfriend1.syncthingfork/)
([source](https://github.com/researchxxl/syncthing-android)). It is the maintained Android app that
[Syncthing's own list](https://docs.syncthing.net/users/contrib.html#android) names. The old official "Syncthing" app
is archived since December 2024: do not use it.

Open it and give it the storage permission. Allow it to ignore battery optimization, or Android stops it.
In Settings → Run Conditions:

- **Run on Wi-Fi**: on.
- **Run on mobile data**: on, if the app should work away from home.

## 3. Pair the two devices

Pair only your own two devices. Never accept a device you do not know.

1. Laptop web page: Actions → Show ID. A QR code appears.
2. Phone: Devices → Add Device → scan the QR code. Name it `laptop`. Save.
3. Laptop web page: accept the "New Device" banner and name the phone. Do **not** tick "Introducer" or "Auto Accept".

## 4. Share `~/Hub`

1. Laptop web page: Add Folder. Label `Hub`, Folder Path `~/Hub`, Folder Type **Send & Receive**.
   Tab Sharing: tick only your phone. Save.
2. Phone: accept the new folder. Path `/storage/emulated/0/Hub` (the app looks there), Folder Type **Send & Receive**.
3. Wait until both sides say "Up to Date".

`uv run hubd doctor` must show `✔` on every Syncthing line, shared with your phone only.

## 5. Build the app and install it

Needs Java 21 and the Android SDK on the laptop (`ANDROID_HOME`, or `sdk.dir=<path>` in `android/local.properties`).

```bash
./scripts/release-apk.sh
cp android/app/build/outputs/apk/release/app-release.apk ~/Hub/sprint-hub.apk
```

On the phone, open `Hub/sprint-hub.apk` in the Files app and allow that app to install. Then delete the file:
`rm ~/Hub/sprint-hub.apk`. (With a USB cable instead: `adb install -r android/app/build/outputs/apk/release/app-release.apk`.)

The first run of the script makes the signing key `~/.config/sprint-hub/apk.p12` and its password `apk.pass`.
**Keep a copy of both.** An update installs over the app only when it is signed with the same key.

**An update**, such as from 0.10.0 to 0.11.0:

1. Restart hubd first (step 7, the last commands): the new app shows only what the new hubd sends. From before
   0.10.0 also run `uv run hubd install-hook` once, else permission questions of step chats stay in the terminal.
2. Run the two commands above again and open the file on the phone. Android says *Update*; the pairing stays, and from
   0.10.0 on the first fingerprint puts it behind the lock.
3. Turn the notifications on (step 9).

## 6. All files access

The phone needs a fingerprint first: the app opens only with one. Open the app, touch the sensor. Tap **Open the
setting**, turn the switch on, come back. The app has no internet permission.

## 7. Turn the phone on in hubd

Add this line to `~/Hub/hub.toml`:

```toml
phone = true
```

Then restart hubd, when no run and no chat is going:

```bash
systemctl --user restart hubd     # with the service (hubd install-service)
pkill -x hubd                     # without it; then open sprint-hub again
```

A minute later the app on the phone shows your projects.

## 8. Pair the app

```bash
uv run hubd phone pair
```

On the phone tap **Pair this phone**, type the code, tap **Pair**. Without this the app only reads. Once is enough, until
a finger is added to the phone: see the next part.

`uv run hubd doctor` also checks that the key is there, that only you can read it, and that no tap from the phone
waits in the vault for more than an hour.

### The app opens only with a fingerprint

It asks when it opens, and again after 2 minutes away from it. Until then it shows nothing, its page in the list of
last apps is empty, and nothing can be sent.

- **The key is locked too**, not only the screen. The key that signs your taps is encrypted with a key in the phone's
  secure hardware that works only right after your finger. The app keeps it in memory while it is open and forgets it
  when it locks.
- **A new finger on the phone** makes that key unusable for ever. The app says so and wants a new code: `uv run hubd
  phone pair`, wait for Syncthing, tap **Pair again**. So someone who
  knows your PIN and adds a finger still cannot send anything as you.
- **Never the PIN or a pattern.** But Android cannot be told "finger, not face": a phone whose face unlock is *strong*
  (Android's word, few phones have it) may offer that too.
- **Too many wrong tries:** lock the phone, unlock it with the PIN, come back. After the first five, waiting 30 seconds
  also works.
- **Notifications go on** and show only the project and the step. A tap asks for the finger, then opens the page.
- **What it does not protect:** the files in the folder `Hub`. Whoever holds the unlocked phone can read them in the
  Files app, or clear the app's data and read there, but not send anything.
- Before Android 13 a phone cannot leave out only the picture in the list of last apps. There the app marks itself as
  secret when you leave it, which does the same but is not tried on a real one.

## 9. Notifications

In the app: + → the wheel → *Notify me*. Android asks once. Each kind has its own switch, and a project, a step or the
notification itself can be muted. A tap opens the chat or the report it is about.

In a chat without a step, *Claude answered in a chat* rings when an answer is done, unless that chat is on the screen.

The app has no internet: nothing is pushed. A small service watches the folder Syncthing writes and shows one fixed
notification while it does (hide it in Android's settings, under *Watches for news*).

- **Why not a check every 15 minutes**: that is the shortest Android allows, and it stretches it when the phone lies
  still. A question would come 15 minutes late or more.
- **Battery**: the app itself has no timer and no wake lock. It reads one small file when Syncthing writes one, and
  wakes once a day at 20:00 for the plan. Syncthing costs more: it has to stay connected.
- **What stops it**: *Stop* in Android's list of active apps (open the app once), *Force stop* (open the app once), or
  the battery saver of some makers. Set the battery of this app **and of Syncthing** to *Unrestricted*: when Android
  stops Syncthing, no file comes and nothing can ring.

## 10. Try a step on the laptop's screen

Optional. A report that names something to try (a line `Test:`) has a `test` button. The picture opens in AVNC and comes over Tailscale.

1. Laptop: `sudo pacman -S --needed wayvnc sway tailscale`, then `sudo systemctl enable --now tailscaled` and `sudo tailscale up`.
2. Phone: install Tailscale, log in with the same account and turn it on. Install
   [AVNC](https://f-droid.org/packages/com.gaurav.avnc/).
3. Tap `test`, then `open the screen`. The password goes to AVNC by itself. AVNC may ask to trust the certificate: it is new each time.
4. `done` turns it off. So do *Checked* and *Ask changes*, 2 minutes without a viewer, 30 minutes in all, and sleep.

Whoever is connected can use the whole laptop as you. What guards it: [HUB-DESIGN](HUB-DESIGN.md), section 8.

## Lost phone

1. `uv run hubd phone pair`. The old phone's taps are refused from now on, also without a restart.
2. Laptop web page: Devices → the phone → Edit → Remove. It gets no more files.

What was already synced is still on the lost phone.

## When something is wrong

| You see | Do |
|---|---|
| The app's numbers are old | Wake the laptop. Away from home, check "Run on mobile data" in Syncthing-Fork. |
| The app finds no folder or no file | Step 4 path, then step 7. "Change folder" in the app picks another one. |
| "This phone only reads" | Step 8. |
| "A new finger was added" | Step 8 again, with a new code from `uv run hubd phone pair`. |
| "No fingerprint yet" | Add one in Android's settings. The app has a button that opens the page. |
| No notifications | Step 9: the switch, the kinds, the muted ones, then the battery setting of both apps. |
| A permission question of a step says to answer on the laptop | `uv run hubd install-hook` once. Runs that start after it ask on the phone. |
| "older than 30 minutes" on a start or a stop | The laptop got the tap too late. Tap again when it is awake. |
| "no way to the laptop" on a test | Turn Tailscale on, on the phone. |
| "Tailscale does not run on the laptop" | `sudo systemctl enable --now tailscaled` |
| "has Claude settings of its own" on a new chat | Run `claude` in that folder on the laptop once and answer its question. |
| Doctor: "syncthing is not running" | `systemctl --user enable --now syncthing` |
| Doctor: "older than an hour" | hubd is not running, or runs without `phone = true`: step 7. |
| Now: "N sync conflicts in the vault" | Two sides edited one file. Keep what you want in the original, delete the `.sync-conflict-` copy. |

## Obsidian (optional)

To read the vault's markdown on the phone, install Obsidian and open the `Hub` folder as a vault. Reading only: since
0.10.0 a `verdict:` written in a step file does nothing, because every app with file access can write there. Approve and
ask changes in Sprint Hub, on the phone or the PC. Decision records:
`docs/decisions/0002-vault-sync.md`, `docs/decisions/0005-phone-app.md`.
