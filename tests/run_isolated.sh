#!/bin/bash
# Runs the end-to-end tests inside an invisible GNOME session (gnome-shell --headless):
# its own screen, keyboard focus, clipboard and D-Bus. Nothing appears on your
# screen and nothing is typed into your windows, so you can keep working.
#   tests/run_isolated.sh [pytest args]
set -u
HERE="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"

if [ "${1:-}" != "--inner" ]; then
  for v in $(env | grep -oE '^[A-Z_]+_VSCODE_SNAP_ORIG'); do
    o=${v%_VSCODE_SNAP_ORIG}; val="${!v}"; if [ -z "$val" ]; then unset "$o"; else export "$o=$val"; fi; unset "$v"
  done
  unset GSETTINGS_SCHEMA_DIR GTK_EXE_PREFIX GTK_PATH GIO_MODULE_DIR GTK_IM_MODULE_FILE LOCPATH
  RUN="$(mktemp -d /tmp/bolo-e2e.XXXXXX)"
  chmod 700 "$RUN"
  dbus-run-session -- bash "$0" --inner "$RUN" "$@"
  rc=$?
  # stop every Bolo that belonged to the invisible session
  for p in $(pgrep -f "bolo daemon"); do
    tr '\0' '\n' < "/proc/$p/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$RUN" && kill "$p"
  done
  rm -rf "$RUN"
  exit $rc
fi

shift
RUN="$1"; shift
export XDG_RUNTIME_DIR="$RUN"
unset DISPLAY WAYLAND_DISPLAY BOLO_SOCKET
"$HERE/.venv/bin/python" "$HERE/tests/fake_systemd.py" &   # lets gnome-shell start its X11 services
SYSTEMD_PID=$!
sleep 0.5
before="$(ls /tmp/.X11-unix)"
gnome-shell --headless --wayland --virtual-monitor 1280x800 --wayland-display wl-bolo-test \
  > "$RUN/shell.log" 2>&1 &
SHELL_PID=$!
for _ in $(seq 80); do [ -S "$RUN/wl-bolo-test" ] && break; sleep 0.25; done
for _ in $(seq 40); do
  new="$(comm -13 <(echo "$before" | sort) <(ls /tmp/.X11-unix | sort) | head -1)"
  [ -n "$new" ] && break; sleep 0.25
done
if [ ! -S "$RUN/wl-bolo-test" ] || [ -z "$new" ]; then
  echo "invisible GNOME session did not start; see $RUN/shell.log"; kill $SHELL_PID; exit 1
fi
export WAYLAND_DISPLAY=wl-bolo-test DISPLAY=":${new#X}" BOLO_ISOLATED=1
# Xwayland needs the auth cookie mutter wrote (normally handed to gnome-session)
for _ in $(seq 20); do
  auth="$(ls "$RUN"/.mutter-Xwaylandauth.* 2>/dev/null | head -1)"; [ -n "$auth" ] && break; sleep 0.25
done
export XAUTHORITY="$auth"
sleep 2
# A headless GNOME screen has no keyboard, so windows never get keyboard focus.
# Keep a virtual keyboard plugged in for the whole run (a remote-desktop session),
# and press Escape once to leave the Activities overview GNOME starts in.
"$HERE/.venv/bin/python" - <<'PY' &
import time
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
rd = "org.gnome.Mutter.RemoteDesktop"
sp = bus.call_sync(rd, "/org/gnome/Mutter/RemoteDesktop", rd, "CreateSession", None, None, 0, 5000, None).unpack()[0]
S = rd + ".Session"
bus.call_sync(rd, sp, S, "Start", None, None, 0, 5000, None)
time.sleep(1)
for down in (True, False):
    bus.call_sync(rd, sp, S, "NotifyKeyboardKeysym", GLib.Variant("(ub)", (0xff1b, down)), None, 0, 5000, None)
while True:
    time.sleep(3600)
PY
KEYBOARD_PID=$!
sleep 1
# gsd-media-keys asks for the keyring before running a shortcut command; without one on
# this bus it waits for the 25 s D-Bus timeout first. Give the session its own keyring.
unset GNOME_KEYRING_CONTROL SSH_AUTH_SOCK
mkdir -p "$RUN/keyring"
gnome-keyring-daemon --foreground --components=secrets --control-directory="$RUN/keyring" \
  > "$RUN/keyring.log" 2>&1 &
KEYRING_PID=$!
sleep 0.5
/usr/libexec/gsd-media-keys > "$RUN/gsd.log" 2>&1 &   # runs the Bolo keyboard shortcut
GSD_PID=$!
sleep 2
cd "$HERE"
if [ "${1:-}" = "--cmd" ]; then   # debugging: run any command inside the invisible session
  shift; "$@"; rc=$?
else
  if [ $# -eq 0 ]; then set -- tests/test_e2e.py tests/test_shortcut_e2e.py tests/test_setup_e2e.py; fi
  BOLO_E2E=1 .venv/bin/python -m pytest -v -x -p no:cacheprovider "$@"
  rc=$?
fi
kill $KEYBOARD_PID $KEYRING_PID $GSD_PID $SHELL_PID $SYSTEMD_PID 2>/dev/null
wait $SHELL_PID 2>/dev/null
exit $rc
