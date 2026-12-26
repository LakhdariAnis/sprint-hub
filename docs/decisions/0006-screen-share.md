# ADR 0006 — Screen share: the laptop on the phone

Date: 2026-12-25 · Status: proposed

## Problem
Some steps need Anis to try something on the laptop, and he is often away from it with only his phone. The phone app
shows reports and chats, but he cannot click through a result, open a file or use the browser on the laptop. The share
must run only when he needs it, and nobody else may reach it: whoever connects controls the whole laptop.

## Options
1. **Do nothing.** He tests when he is back at the laptop. Nothing to install and nothing listens. Steps wait.
2. **wayvnc over Tailscale, shown in AVNC.** Tried in step 1609.
   - Install: `wayvnc` and `tailscale` on the laptop, Tailscale and AVNC on the phone. One account (Tailscale).
   - Good: small (70 MB RAM), encrypted, listens on one address only, opens from a link with the password in it.
   - Can go wrong: two apps on the phone; a virtual screen shuffles the workspaces on this desktop; sharing one single
     window does not work in 0.10.2.
3. **wayvnc over Tailscale, shown inside sprint-hub.**
   - Good: one app.
   - Can go wrong: the phone app needs the internet permission it avoids today, and picture, touch, zoom and the Super
     keys have to be built and kept working.
4. **Sunshine with Moonlight, over Tailscale.** Made for games. Not tried, because option 2 was good enough.

AnyDesk is out: it takes no incoming connections on Wayland.

## Decision
TODO(Anis)
- Which option do you pick? In the step you said yes to option 2, with app buttons and a Whole screen button.
- May `tailscaled` start with the PC, with Tailscale itself off (`tailscale down`) until a tap? Otherwise the share does
  not work after a reboot until you start it at the laptop with sudo.

## Why
TODO(Anis)
- Why is this worth more than testing at the laptop (option 1)?
- What does it cost you: a Tailscale account, two apps on the phone, upkeep?
- What would make you drop it, or move the screen into sprint-hub (option 3)?
