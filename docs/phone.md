# Phone: read and approve from Obsidian

The vault `~/Hub` syncs to your phone with Syncthing. You open it in Obsidian, edit a step's `## Review`
(`verdict: approve`), and hubd on the laptop acts on it (step 705). Files go from device to device. No cloud, no relay of
your files to anyone else. Plan about 30 minutes. Decision record: `docs/decisions/0002-vault-sync.md`.

This is not Remote Control. Remote Control (runs listed in the Claude phone app) is off by default; `remote_control: true`
on a project or a step turns it on.

## 1. Laptop: install and start Syncthing

```bash
sudo pacman -S --needed syncthing
systemctl --user enable --now syncthing
systemctl --user status syncthing --no-pager
```

The web page is at <http://127.0.0.1:8384>. Syncthing listens on `127.0.0.1` only: leave it so.
Set a GUI password: Actions → Settings → GUI. `hubd doctor` reads the API key from
`~/.local/state/syncthing/config.xml` (or `~/.config/syncthing/config.xml`); no other setup for hubd.

Write the ignore file (also done by `hubd init`):

```bash
cd ~/Projects/sprint-hub
uv run hubd doctor --fix
cat ~/Hub/.stignore
```

It ignores `.obsidian/workspace*` (Obsidian rewrites it on every open). Chat logs (`chats/`) are synced unless you
remove the `//` before `// /chats/` in `~/Hub/.stignore` (see `sprint/questions/706.md`).

## 2. Phone: install the apps

- Syncthing-Fork (F-Droid) or Syncthing (Google Play). Open it, accept the permissions, set it to run on **Wi-Fi only**
  (Settings → Run Conditions) to save battery.
- Obsidian (Google Play or obsidian.md).

## 3. Pair the two devices by id

Pair only your own two devices. Never accept a device you do not know.

1. Laptop: Actions → Show ID. A QR code and a long id.
2. Phone, Syncthing: Devices → `+` → scan the QR code (or type the id). Name it `laptop`. Save.
3. Laptop web page: a banner "New Device" appears. Accept it. Name the phone (e.g. `pixel`).
   Do **not** tick "Introducer" or "Auto Accept". Leave addresses on `dynamic`.
4. Both lists show the other device as "Connected". If not, allow both to use local discovery on the same Wi-Fi.

Do not switch to relays only: on the same Wi-Fi the devices connect directly. Files stay encrypted between your two
devices either way. Never share the folder with a third device.

## 4. Share `~/Hub` as send-receive

1. Laptop web page: Add Folder. Label `Hub`, Folder Path `~/Hub`. Folder Type **Send & Receive**.
2. Tab Sharing: tick only your phone.
3. Tab Ignore Patterns: leave empty (the folder's `.stignore` is read as is).
4. Save. On the phone, accept the "New Folder" banner: path `/storage/emulated/0/Hub` (or any folder), type
   **Send & Receive**.
5. Wait until both sides say "Up to Date".

## 5. Open it in Obsidian on the phone

Obsidian → Open folder as vault → pick the `Hub` folder. Check that `deadlines.md` and `projects/` are there.

## 6. Check from the laptop

```bash
cd ~/Projects/sprint-hub
uv run hubd doctor
```

Every Syncthing line is `✔`, and the "shared with" lines name only your phone. A name you do not know = stop, remove
that device in the Syncthing web page.

Try it: edit `deadlines.md` in Obsidian. Within a minute the hub's Today shows the change. To approve, write in the
step file under `## Review`: `hours:` first (if you want to), then `verdict: approve` last.

## When something is wrong

- Today shows "N sync conflicts in the vault": both sides edited one file before they synced. Syncthing kept both,
  next to each other, as `name.sync-conflict-<date>-<id>.md`. hubd never merges or deletes them. Open both in Obsidian,
  keep what you want in the original, delete the copy by hand.
- Doctor says "syncthing is not running": `systemctl --user enable --now syncthing`.
- Doctor says "not a Syncthing folder": redo step 4, with the exact path `~/Hub`.
- The laptop was asleep: nothing syncs until it wakes. Nothing is lost.
