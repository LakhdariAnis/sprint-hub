#!/usr/bin/env bash
# The headless phone for checks. Never opens a window, never touches another device or ~/Hub.
#   emulator.sh start            make it if it is not there, start it, wait until it is ready
#   emulator.sh files [kind]     put a demo state.json, report and chat on it: fresh (default), old, broken, newer,
#                                empty or none (the state file only)
#   emulator.sh app              install the release build and give it All files access
#   emulator.sh stop
# First time: sdkmanager "emulator" "system-images;android-36;default;x86_64"
set -euo pipefail
cd "$(dirname "$0")"
SDK=$(sed -n 's/^sdk.dir=//p' local.properties 2>/dev/null || true)
SDK=${SDK:-${ANDROID_HOME:?set ANDROID_HOME, or sdk.dir in android/local.properties}}
export ANDROID_HOME=$SDK ANDROID_SDK_ROOT=$SDK
NAME=sprint-hub PORT=5580
# avdmanager and the emulator do not look in the same place by themselves.
export ANDROID_AVD_HOME=${ANDROID_AVD_HOME:-$HOME/.android/avd}
LOG=${TMPDIR:-/tmp}/sprint-hub-emulator.log
FIXTURES=../tests/fixtures/phone
adb() { "$SDK/platform-tools/adb" -s "emulator-$PORT" "$@"; }

case "${1:-}" in
start)
  if [ ! -d "$ANDROID_AVD_HOME/$NAME.avd" ]; then
    mkdir -p "$ANDROID_AVD_HOME"
    echo no | "$SDK/cmdline-tools/latest/bin/avdmanager" create avd -n $NAME -d pixel_6 \
      -k "system-images;android-36;default;x86_64" >/dev/null
  fi
  if ! adb get-state >/dev/null 2>&1; then
    setsid "$SDK/emulator/emulator" -avd $NAME -port $PORT -no-window -no-audio -no-boot-anim -no-snapshot \
      -gpu host -memory 2048 >"$LOG" 2>&1 </dev/null &
  fi
  for _ in $(seq 120); do
    [ "$(adb shell getprop sys.boot_completed 2>/dev/null)" = 1 ] && adb shell ls /sdcard/Download >/dev/null 2>&1 &&
      echo "ready: emulator-$PORT" && exit
    grep -q '^\(ERROR\|FATAL\)' "$LOG" 2>/dev/null && ! pgrep -f "avd $NAME " >/dev/null && cat "$LOG" >&2 && exit 1
    sleep 1
  done
  echo "not ready after 2 minutes, see $LOG" >&2
  exit 1
  ;;
files)
  tmp=$(mktemp)
  trap 'rm -f "$tmp"' EXIT
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  fresh() { sed "s/\"written_at\": \"[^\"]*\"/\"written_at\": \"$now\"/" "$1"; }
  case "${2:-fresh}" in
  fresh) fresh $FIXTURES/state.json >"$tmp" ;;
  old) cp $FIXTURES/state.json "$tmp" ;;
  broken) head -c 500 $FIXTURES/state.json >"$tmp" ;;
  newer) sed 's/"version": 1/"version": 2/' $FIXTURES/state.json >"$tmp" ;;
  empty) fresh $FIXTURES/state-empty.json >"$tmp" ;;
  none) adb shell rm -f /sdcard/Hub/phone/state.json && exit ;;
  *) echo "unknown kind: $2" >&2 && exit 1 ;;
  esac
  # As Syncthing does it: write beside it, then rename.
  adb shell mkdir -p /sdcard/Hub/phone
  adb push "$tmp" /sdcard/Hub/phone/state.json.tmp >/dev/null
  adb shell mv /sdcard/Hub/phone/state.json.tmp /sdcard/Hub/phone/state.json
  adb shell mkdir -p /sdcard/Hub/projects
  adb push $FIXTURES/reports/demo/103/. /sdcard/Hub/projects/demo/reports/103 >/dev/null
  adb push $FIXTURES/chats/. /sdcard/Hub/phone/chats >/dev/null
  ;;
app)
  adb install -r app/build/outputs/apk/release/app-release.apk
  adb shell appops set --uid dev.anis.sprinthub MANAGE_EXTERNAL_STORAGE allow
  ;;
stop) adb emu kill ;;
*) sed -n '2,8s/^# \{0,1\}//p' "$0" && exit 1 ;;
esac
