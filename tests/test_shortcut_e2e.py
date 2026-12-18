"""The real GNOME shortcut and the real dock launcher drive Bolo.

Presses Ctrl+Super+Space as real key events (GNOME runs `bolo toggle`), and
launches bolo.desktop the way the dock does. Uses the default socket, so it
temporarily replaces a running Bolo with a test one. BOLO_E2E=1 only.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from test_e2e import FIX, ROOT, tstate, wait, wait_for_quiet

pytestmark = pytest.mark.skipif(os.environ.get("BOLO_E2E") != "1", reason="set BOLO_E2E=1")
BIN = str(Path.home() / ".local/bin/bolo")
KS = {"ctrl": 0xffe3, "super": 0xffeb, "space": 0x20, "r": 0x72}


def keys(*names):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    rd = "org.gnome.Mutter.RemoteDesktop"
    sp = bus.call_sync(rd, "/org/gnome/Mutter/RemoteDesktop", rd, "CreateSession", None, None, 0, 5000, None).unpack()[0]
    S = rd + ".Session"
    bus.call_sync(rd, sp, S, "Start", None, None, 0, 5000, None)
    for n in names:
        bus.call_sync(rd, sp, S, "NotifyKeyboardKeysym", GLib.Variant("(ub)", (KS[n], True)), None, 0, 5000, None)
    time.sleep(0.05)
    for n in reversed(names):
        bus.call_sync(rd, sp, S, "NotifyKeyboardKeysym", GLib.Variant("(ub)", (KS[n], False)), None, 0, 5000, None)
    bus.call_sync(rd, sp, S, "Stop", None, None, 0, 5000, None)


def status():
    r = subprocess.run([BIN, "status"], capture_output=True, text=True, timeout=20)
    return json.loads(r.stdout) if r.stdout.strip() else {}


@pytest.fixture(scope="module")
def test_daemon(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sc")
    (tmp / "config").mkdir()
    (tmp / "config" / "config.json").write_text(json.dumps({"sounds": False}))
    subprocess.run([BIN, "quit"], capture_output=True, timeout=20)
    time.sleep(0.8)
    env = dict(os.environ, BOLO_DATA_DIR=str(tmp / "data"), BOLO_CONFIG_DIR=str(tmp / "config"),
               BOLO_AUDIO_FILE=str(FIX / "tum.wav"), BOLO_AUDIO_SPEED="2", BOLO_AUDIO_TAIL="0.5",
               BOLO_TTS_FAKE="1", BOLO_TTS_SINK="fakesink sync=true")
    subprocess.run([BIN, "ping"], env=env, capture_output=True, timeout=30)
    yield tmp
    subprocess.run([BIN, "quit"], capture_output=True, timeout=20)
    time.sleep(0.8)
    if not os.environ.get("BOLO_ISOLATED"):
        subprocess.run([BIN, "ping"], capture_output=True, timeout=30)   # bring the real one back


@pytest.fixture()
def target(tmp_path):
    wait_for_quiet()
    f = tmp_path / "t.json"
    p = subprocess.Popen([sys.executable, str(ROOT / "tests" / "e2e_target.py"), str(f)])
    assert wait(lambda: f.exists() and json.loads(f.read_text())["focused"], 5), "target not focused"
    yield p, f
    p.terminate()


def test_keyboard_shortcut_starts_and_stops(test_daemon, target):
    lost = tstate(target)["focus_lost"]
    keys("ctrl", "super", "space")
    assert wait(lambda: status().get("state") == "listening", 8), "shortcut did not start Bolo"
    time.sleep(2.5)
    assert tstate(target)["focused"]
    keys("ctrl", "super", "space")
    st = wait(lambda: (s := status()).get("state") == "idle" and s, 15)
    assert st["last"]["status"] == "inserted", st
    time.sleep(0.4)
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "
    assert tstate(target)["focus_lost"] == lost


def test_dock_launcher_toggles(test_daemon, target):
    desktop = str(Path.home() / ".local/share/applications/bolo.desktop")
    subprocess.run(["gio", "launch", desktop], timeout=20)
    assert wait(lambda: status().get("state") == "listening", 8), "launcher did not start Bolo"
    time.sleep(2.5)
    assert tstate(target)["focused"]
    subprocess.run(["gio", "launch", desktop], timeout=20)
    st = wait(lambda: (s := status()).get("state") == "idle" and s, 15)
    assert st["last"]["status"] == "inserted", st
    time.sleep(0.4)
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "


def test_read_aloud_shortcut_reads_copied_text_then_pauses(test_daemon, target):
    """Ctrl+Super+R (GNOME runs `bolo read`): copied text is read aloud; pressing it again pauses."""
    from gi.repository import Gio
    key = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/bolo-read/"
    s = Gio.Settings.new_with_path("org.gnome.settings-daemon.plugins.media-keys.custom-keybinding", key)
    if s.get_string("binding") != "<Control><Super>r":
        pytest.skip("the read-aloud shortcut is not installed (bolo hotkey read)")
    subprocess.run(["wl-copy", "The shortcut reads what you copied. And it keeps going."], timeout=5)
    time.sleep(0.4)
    # wl-copy itself takes focus for a moment (see inject.py); count from after it
    assert wait(lambda: tstate(target)["focused"], 3)
    time.sleep(0.3)
    lost = tstate(target)["focus_lost"]
    keys("ctrl", "super", "r")
    rd = lambda: status().get("reader") or {}  # noqa: E731
    st = wait(lambda: (s := rd()).get("state") == "playing" and s, 10)
    assert st and st["highlight"] == "The shortcut reads what you copied.", rd()
    keys("ctrl", "super", "r")
    assert wait(lambda: rd().get("state") == "paused", 8), rd()
    keys("ctrl", "super", "r")
    assert wait(lambda: rd().get("state") == "playing", 8), rd()
    assert tstate(target)["focus_lost"] == lost, "the shortcut moved keyboard focus"
    assert tstate(target)["text"] == "", "the shortcut typed something"
    subprocess.run([BIN, "player", "close"], capture_output=True, timeout=20)
