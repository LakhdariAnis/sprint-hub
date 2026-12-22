#!/usr/bin/env bash
# Builds the app for the phone, signed with this laptop's own key, so an update installs over the old one.
# The key is made on the first run in ~/.config/sprint-hub/ (never in git). Keep a copy: with another key
# the phone only takes the app after the old one is uninstalled.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
export SPRINT_HUB_KEYS=${SPRINT_HUB_KEYS:-$HOME/.config/sprint-hub}
key=$SPRINT_HUB_KEYS/apk.p12 pass=$SPRINT_HUB_KEYS/apk.pass

if [ -e "$key" ] || [ -e "$pass" ]; then
  # Never make a new one over half a pair: the other half may come back from a backup.
  [ -f "$key" ] && [ -f "$pass" ] || { echo "only one of $key and $pass is there: restore the other" >&2; exit 1; }
else
  mkdir -p "$SPRINT_HUB_KEYS"
  od -An -N24 -tx1 /dev/urandom | tr -d ' \n' >"$pass.new"
  rm -f "$key.new"
  keytool -genkeypair -storetype pkcs12 -keystore "$key.new" -storepass:file "$pass.new" -alias sprint-hub \
    -keyalg RSA -keysize 3072 -validity 36500 -dname "CN=sprint-hub" >/dev/null
  mv "$pass.new" "$pass"
  mv "$key.new" "$key"
  echo "new signing key: $key (keep a copy of it and of $pass)"
fi

cd "$root/android"
${GRADLEW:-./gradlew} assembleRelease
echo "APK: $root/android/app/build/outputs/apk/release/app-release.apk"
