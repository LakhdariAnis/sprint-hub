# ADR 0003 — Phone push: ntfy self-hosted over Tailscale

Date: 2026-11-29 · Status: proposed

## Problem
When a step finishes, asks a question, hits a merge conflict or a deadline is near, Anis only knows if the laptop
screen is in front of them. `Notifier` (ADR 0001) sends desktop notifications with `notify-send`. Nothing reaches the
phone. Steps 707–709 add a phone `Notifier`; this ADR chooses what carries the message.

## What reaches the phone
Only a short line: project, step id and title, plus the kind of event ("done", "question", "conflict", "deadline").
Example: `sprint-hub · 705 · Approve from a file edit: done`.
Nothing else is sent: no code, no diff, no summary, no file paths, no client data (HUB-DESIGN → Security). This
holds for every option below. It matters most for the public and third-party options, where the text leaves the
laptop's network.

## Options
1. **ntfy self-hosted + Tailscale** (HUB-DESIGN choice).
   Anis runs an ntfy server on the laptop (or another own machine). Phone and laptop join one Tailscale network. The
   ntfy app on the phone subscribes to the server's Tailscale address.
   - Install: ntfy server, Tailscale on laptop and phone, ntfy Android app. Three installs, one account (Tailscale).
   - Battery: ntfy holds one connection open; Android usually kills it unless battery optimisation is turned off for
     the app. Tailscale adds a second background app.
   - Cloud / money: free for one user. Tailscale's coordination server is a third party but carries no message text.
   - Can go wrong: laptop asleep or off means no server and no push (HUB-DESIGN open problem 1: reminders when the
     laptop is off). Tailscale logged out on the phone means silent failure. The ntfy server must listen only on the
     Tailscale interface.
2. **ntfy.sh public server.**
   Use the free public server; the topic name is the only secret.
   - Install: ntfy app on the phone, nothing else. No server.
   - Battery: one connection, same as option 1. Can use Google's push (FCM) to save battery on the public server.
   - Cloud / money: free. The text goes through a server Anis does not run.
   - Can go wrong: anyone who guesses or learns the topic can read the lines and send fake ones. Messages pass a
     third party. Breaks "ntfy is reachable only over Tailscale" in HUB-DESIGN Security. Works with the laptop off
     only if the sender is awake, so the laptop gap stays.
3. **Pushover or Gotify.**
   Pushover: paid app (one-time fee), hosted by its company. Gotify: self-hosted like ntfy, with its own Android app.
   - Install: Pushover: account and app. Gotify: a server and its app (same shape as option 1, no gain).
   - Battery: Pushover uses FCM, so it is light. Gotify holds its own connection like ntfy.
   - Cloud / money: Pushover costs money and holds the text. Gotify is free.
   - Can go wrong: Pushover is a vendor Anis does not control. Gotify is one more tool with the same costs as ntfy.
4. **Email.**
   hubd sends a mail to Anis's address.
   - Install: an SMTP account (Gmail app password or another) and a mail app on the phone, which is already there.
   - Battery: none extra.
   - Cloud / money: free, but the line goes through the mail provider, and the app password is a secret in `hub.toml`.
   - Can go wrong: slow, can land in spam, and one mail per event fills the inbox. Mail is not seen as an alert.
     Works with the laptop off only if hubd runs somewhere else.
5. **Claude mobile app notifications only.**
   Use what Remote Control (step 703) already gives.
   - Install: none, step 703 is done.
   - Battery: none extra.
   - Cloud / money: none. Anthropic already sees these sessions.
   - Can go wrong: it covers a live run only. It does not tell "step done and ready to approve", merge conflicts or
     deadline reminders, and Anis cannot control its text.
6. **Do nothing.**
   Check the hub when back at the laptop. No install, no battery, no cloud. A finished step waits unseen; deadlines
   are met only if remembered. Steps 707–709 are not built.

## Decision
TODO(Anis)
- Which option do you pick?
- Is a push worth three installs (ntfy server, Tailscale, ntfy app) over a free public topic?
- Is a public topic acceptable if the text is only project, step id and title?
- Do you want pushes for deadlines too, knowing none arrive while the laptop sleeps?

## Why
TODO(Anis)
- Why does your pick beat doing nothing (option 6) and the Claude app alone (option 5)?
- What does it cost you in deps, upkeep and lock-in, in your own words?
- What would make you drop it later (for example the v2 phone app)?
