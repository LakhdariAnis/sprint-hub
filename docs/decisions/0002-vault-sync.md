# ADR 0002 — Vault sync: Syncthing + Obsidian to approve from the phone

Date: 2026-11-29 · Status: proposed

## Problem
Approving a step today needs the laptop. HUB-DESIGN wants to read a step's summary and approve or request changes
from the phone (Phone → "Approve from Obsidian"). The vault (`~/Hub`) is plain markdown, so the phone needs a copy it
can edit, and hubd needs to see the edit. Step 705 acts on `verdict: approve` / `changes` written in a file;
this ADR chooses how that file gets from the phone to the laptop.

## Options
Costs are about the same for any phone app, so they are listed per option.

1. **Syncthing + Obsidian** (HUB-DESIGN choice).
   Syncthing syncs `~/Hub` between laptop and phone. Obsidian on the phone opens the folder.
   - Install: Syncthing on laptop and phone, pair the two device ids, share one folder. Obsidian app on the phone.
   - Battery: Syncthing runs in the background on Android. It can be set to sync only on Wi-Fi or while charging.
   - Conflicts: if both sides edit one file before syncing, Syncthing keeps both (`*.sync-conflict-*.md`). hubd must
     ignore these copies and Today should warn about them (step 706).
   - Cloud / money: none. Both apps are free. Files go device to device.
   - Can go wrong: laptop asleep means no sync until it wakes. A wrong device id could share the vault with a
     stranger (see HUB-DESIGN Security: known device ids only). A half-synced file may be read by hubd.
2. **Obsidian Sync** (paid, cloud).
   Obsidian's own sync service.
   - Install: log in on both devices.
   - Battery: low, handled inside Obsidian.
   - Conflicts: Obsidian merges text by itself, with fewer copies than Syncthing.
   - Cloud / money: a monthly fee, and the vault lives on Obsidian's servers (project names, step text).
   - Can go wrong: breaks the "no cloud, no shared folders" rule in HUB-DESIGN Security. The laptop side is still an
     Obsidian app, so hubd needs the vault on disk with Obsidian running, or a second sync tool.
3. **Git on the phone.**
   The vault is a git repo; the phone commits and pushes, the laptop pulls.
   - Install: a git client on Android (and Obsidian with a git plugin), a remote (GitHub or a private server).
   - Battery: low, nothing runs between edits.
   - Conflicts: git shows real merge conflicts that Anis must fix by hand, on a phone.
   - Cloud / money: free, but needs a remote that holds the vault. A private remote is one more thing to run.
   - Can go wrong: commit and push are manual or plugin-timed, so an approve can sit unpushed. The laptop needs a pull
     step that hubd would have to run.
4. **A small web page on hubd over Tailscale.**
   hubd serves a review page; the phone opens it in a browser.
   - Install: Tailscale on both devices (already needed for ADR 0003 if that option is chosen). No vault on the phone.
   - Battery: none. Nothing runs until the page is open.
   - Conflicts: none, one source of truth.
   - Cloud / money: free. No cloud.
   - Can go wrong: hubd must listen on the Tailscale interface, which HUB-DESIGN says is a v2 step with TLS and a
     per-device token. It is new web code (page, auth) instead of reuse of a file. Needs the laptop awake and online.
     Deadlines and notes cannot be edited from Obsidian.
5. **Do nothing: approve only on the laptop.**
   - Install: none. Battery, conflicts, cloud, money: none.
   - Can go wrong: a finished step waits until Anis is back at the laptop. Steps 705 and 706 are not built.
     ROADMAP 0.5.0's goal "review and approve from the phone" is not met.

## Decision
TODO(Anis)
- Which option do you pick, and is "approve on the phone" worth the install on both devices?
- Do you accept `sync-conflict` files as a normal case, or do you want an option with none?
- Is a vault copy on the phone acceptable if the phone is lost? (Lock screen only, no disk encryption check here.)
- Do you want to edit deadlines and notes from the phone too, or only the verdict?

## Why
TODO(Anis)
- Why does your pick beat doing nothing (option 5)?
- What does it cost you in deps, upkeep and lock-in, in your own words?
- What would make you drop it later?
