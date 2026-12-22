# Put sprint-hub on your phone

The app shows what needs you and what runs, and you approve, answer, plan and write to step chats from it.
Syncthing copies the vault `~/Hub` between laptop and phone, from device to device: no cloud, no server.
Plan about 30 minutes. Commands run on the laptop, in `~/Projects/sprint-hub`.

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
**Keep a copy of both.** An update installs over the app only when it is signed with the same key: run the same two
commands again after an update.

## 6. All files access

Open the app. Tap **Open the setting**, turn the switch on, come back. The app has no internet permission.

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

On the phone tap **Pair this phone**, type the code, tap **Pair**. Without this the app only reads. Once is enough.

`uv run hubd doctor` also checks that the key is there, that only you can read it, and that no tap from the phone
waits in the vault for more than an hour.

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
| Doctor: "syncthing is not running" | `systemctl --user enable --now syncthing` |
| Doctor: "older than an hour" | hubd is not running, or runs without `phone = true`: step 7. |
| Today: "N sync conflicts in the vault" | Two sides edited one file. Keep what you want in the original, delete the `.sync-conflict-` copy. |

## Obsidian (optional)

To read the vault's markdown on the phone, install Obsidian and open the `Hub` folder as a vault. Approving also works
there: in a step file under `## Review`, write `hours:` (optional), then `verdict: approve` last. Decision records:
`docs/decisions/0002-vault-sync.md`, `docs/decisions/0005-phone-app.md`.
