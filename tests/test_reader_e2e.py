"""End-to-end: the read-aloud player in a real (invisible) GNOME session.

A real daemon, a real floating window, real pointer clicks through Mutter, the real clipboard
and the real GNOME shortcut. Audio goes to `fakesink sync=true` (real-time playback, silent);
one test uses the real online voice. Run through tests/run_isolated.sh tests/test_reader_e2e.py.
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from test_e2e import ROOT, _pointer_click, tstate, wait, wait_for_quiet

pytestmark = pytest.mark.skipif(os.environ.get("BOLO_E2E") != "1",
                                reason="run through tests/run_isolated.sh (clicks on the screen)")

TEXT = ("## Your answer\n\nThe login bug is fixed now. It was a stale token in the cache, which expired too late. "
        "All forty eight tests pass.\n\n- First, pull the new code.\n- Then restart the app.\n- Finally, log in again.\n\n"
        "```bash\nnpm test\n```\n\nThat is all for today. Let me know if anything else breaks. "
        "We can also add a retry when the token expires, and a clearer error message for the user.")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("reader")
    (tmp / "config").mkdir()
    (tmp / "config" / "config.json").write_text(json.dumps(
        {"sounds": False, "english_model": "", "hindi_model": "", "online": False, "read_speed": 1.0}))
    e = dict(os.environ, BOLO_SOCKET=str(tmp / "bolo.sock"), BOLO_DATA_DIR=str(tmp / "data"),
             BOLO_CONFIG_DIR=str(tmp / "config"), BOLO_TTS_FAKE="1", BOLO_TTS_SINK="fakesink sync=true")
    yield e, tmp
    subprocess.run([sys.executable, "-m", "bolo", "quit"], env=e, cwd=ROOT, capture_output=True)


@pytest.fixture(scope="module")
def target(env):
    _, tmp = env
    wait_for_quiet()
    f = tmp / "target.json"
    p = subprocess.Popen([sys.executable, str(ROOT / "tests" / "e2e_target.py"), str(f)])
    for _ in range(50):
        time.sleep(0.1)
        if f.exists() and json.loads(f.read_text())["focused"]:
            break
    else:
        p.kill()
        pytest.fail("target window never got focus")
    yield p, f
    p.terminate()


def bolo(env, *args, stdin=None, extra=None):
    e = dict(env[0], **(extra or {}))
    return subprocess.run([sys.executable, "-m", "bolo", *args], env=e, cwd=ROOT, capture_output=True,
                          text=True, timeout=60, input=stdin)


def rs(env):
    """The reader's status."""
    return json.loads(bolo(env, "status").stdout).get("reader") or {}


def cfg(env):
    return json.loads((Path(env[0]["BOLO_CONFIG_DIR"]) / "config.json").read_text())


def right_click(x, y):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    rd = "org.gnome.Mutter.RemoteDesktop"

    def call(path, iface, m, args=None):
        return bus.call_sync(rd, path, iface, m, args, None, 0, 5000, None)
    sp = call("/org/gnome/Mutter/RemoteDesktop", rd, "CreateSession").unpack()[0]
    S = rd + ".Session"
    call(sp, S, "Start")
    time.sleep(0.3)
    try:
        for _ in range(4):
            call(sp, S, "NotifyPointerMotionRelative", GLib.Variant("(dd)", (-5000.0, -5000.0)))
        call(sp, S, "NotifyPointerMotionRelative", GLib.Variant("(dd)", (float(x), float(y))))
        time.sleep(0.2)
        call(sp, S, "NotifyPointerButton", GLib.Variant("(ib)", (0x111, True)))
        call(sp, S, "NotifyPointerButton", GLib.Variant("(ib)", (0x111, False)))
    finally:
        call(sp, S, "Stop")


def copy(text):
    subprocess.run(["wl-copy", text], timeout=5)
    time.sleep(0.4)


def playing(env, timeout=10):
    return wait(lambda: (s := rs(env)).get("state") == "playing" and s, timeout)


def test_read_text_opens_player_and_speaks_in_order(env, target):
    lost = tstate(target)["focus_lost"]
    r = bolo(env, "read", "-", stdin=TEXT)
    assert r.returncode == 0, r.stderr
    st = playing(env)
    assert st and st["visible"], rs(env)
    assert st["sentences"] == 10 and st["highlight"] == "Your answer."
    a = st["position"]
    time.sleep(1.5)
    st = rs(env)
    assert 1.2 < st["position"] - a < 1.9, st
    assert st["time_label"].startswith("0:0")
    # it moves on to the next sentences by itself
    assert wait(lambda: rs(env)["sentence"] >= 1, 8)
    assert rs(env)["highlight"] == "The login bug is fixed now."
    assert tstate(target)["focus_lost"] == lost, "the player took keyboard focus"
    assert tstate(target)["text"] == "", "something was typed into the app"


def test_speed_buttons(env, target):
    lost = tstate(target)["focus_lost"]
    b = rs(env)["buttons"]
    _pointer_click(*b["faster"])
    time.sleep(0.2)
    _pointer_click(*b["faster"])
    st = wait(lambda: (s := rs(env))["speed"] == 1.5 and s, 3)
    assert st and st["speed_label"] == "1.5×", rs(env)
    assert cfg(env)["read_speed"] == 1.5           # remembered for next time
    a, t = rs(env)["position"], time.time()
    time.sleep(2)
    s = rs(env)
    rate = (s["position"] - a) / (time.time() - t)
    assert 1.25 < rate < 1.7, rate
    _pointer_click(*b["slower"])
    assert wait(lambda: rs(env)["speed"] == 1.25, 3)
    for _ in range(8):
        _pointer_click(*b["faster"])
    assert wait(lambda: rs(env)["speed"] == 2.5, 3), "speed must stop at 2.5x"
    for _ in range(9):
        _pointer_click(*b["slower"])
    assert wait(lambda: rs(env)["speed"] == 0.5, 3), "speed must stop at 0.5x"
    _pointer_click(*b["faster"])
    _pointer_click(*b["faster"])
    assert wait(lambda: rs(env)["speed"] == 1.0, 3)
    assert tstate(target)["focus_lost"] == lost


def test_pause_play_and_skip_buttons(env, target):
    b = rs(env)["buttons"]
    bolo(env, "player", "seek", "12")
    assert wait(lambda: rs(env)["position"] >= 12, 3)
    _pointer_click(*b["play"])
    st = wait(lambda: (s := rs(env))["state"] == "paused" and s, 3)
    assert st and st["play_label"] == "▶"
    p = st["position"]
    time.sleep(1)
    assert abs(rs(env)["position"] - p) < 0.05, "paused audio kept moving"
    _pointer_click(*b["back"])
    st = wait(lambda: abs(rs(env)["position"] - (p - 5)) < 0.1 and rs(env), 3)
    assert st and st["state"] == "paused", rs(env)          # skipping keeps it paused
    _pointer_click(*b["forward"])
    _pointer_click(*b["forward"])
    assert wait(lambda: abs(rs(env)["position"] - (p + 5)) < 0.1, 3), (p, rs(env))
    _pointer_click(*b["play"])
    st = wait(lambda: (s := rs(env))["state"] == "playing" and s, 3)
    assert st and st["play_label"] == "⏸"
    time.sleep(0.6)
    assert rs(env)["position"] > p + 5.3


def test_sentence_buttons_and_clicking_text(env, target):
    b = rs(env)["buttons"]
    st = rs(env)
    cur = st["sentence"]
    _pointer_click(*b["next"])
    assert wait(lambda: rs(env)["sentence"] == cur + 1, 3), (cur, rs(env))
    st = rs(env)
    assert abs(st["position"] - st["starts"][cur + 1]) < 0.4
    time.sleep(2)
    _pointer_click(*b["prev"])            # >1.5 s into it: back to its own start
    assert wait(lambda: abs((s := rs(env))["position"] - s["starts"][cur + 1]) < 0.4, 3)
    _pointer_click(*b["prev"])            # right at the start: the sentence before
    assert wait(lambda: rs(env)["sentence"] == cur, 3)
    bolo(env, "player", "sentence", "0")
    assert wait(lambda: rs(env)["sentence"] == 0, 3)
    # click on the third sentence's words
    time.sleep(0.3)
    pt = rs(env)["text_rects"][2]
    assert pt, rs(env)["text_rects"]
    _pointer_click(*pt)
    st = wait(lambda: (s := rs(env))["sentence"] == 2 and s, 3)
    assert st and st["highlight"].startswith("It was a stale token"), rs(env)
    assert st["state"] == "playing"


def test_drag_moves_the_player_and_it_is_remembered(env, target):
    st = rs(env)
    x, y, w, h = st["window"]
    grip = st["buttons"]["grip"]
    _pointer_click(*grip, drag_to=[grip[0] - 400, grip[1] - 250])
    time.sleep(0.4)
    st = rs(env)
    assert abs(st["window"][0] - (x - 400)) <= 3 and abs(st["window"][1] - (y - 250)) <= 3, st["window"]
    assert cfg(env)["reader_pos"] == st["window"][:2]
    assert st["state"] == "playing", "dragging must not pause"


def test_seekbar_click_jumps(env, target):
    st = rs(env)
    sx, sy = st["buttons"]["seekbar"]
    x, _y, w, _h = st["window"]
    # a click at 80% of the bar's width (the bar spans the card minus padding)
    left, right = x + 14 + 8, x + w - 14 - 8
    _pointer_click(int(left + 0.8 * (right - left)), sy)
    st = wait(lambda: (s := rs(env))["position"] > s["duration"] * 0.6 and s, 3)
    assert st, rs(env)


def test_copied_text_and_the_same_command_toggles(env, target):
    copy("Copied paragraph number one. It talks about the weather in Delhi today.")
    r = bolo(env, "read")
    assert r.returncode == 0, r.stderr + r.stdout
    st = wait(lambda: (s := rs(env))["highlight"] == "Copied paragraph number one." and s, 5)
    assert st and st["sentences"] == 2
    assert playing(env)
    bolo(env, "read")                       # same text again = pause
    assert wait(lambda: rs(env)["state"] == "paused", 3)
    bolo(env, "read")                       # and resume
    assert playing(env, 3)
    copy("A different text now. This one starts over from the beginning.")
    bolo(env, "read")
    st = wait(lambda: (s := rs(env))["highlight"].startswith("A different text now.") and s, 5)
    assert st and st["position"] < 1.5


def test_clipboard_button_in_the_player(env, target):
    copy("The clipboard button reads this text. Reading it from the little clipboard button.")
    _pointer_click(*rs(env)["buttons"]["clipboard"])
    st = wait(lambda: (s := rs(env))["highlight"] == "The clipboard button reads this text." and s, 5)
    assert st and st["state"] == "playing", rs(env)


def test_nothing_copied_shows_a_message(env, target):
    copy(" ")
    r = bolo(env, "read", "clip")
    assert r.returncode == 1
    assert "Nothing to read" in rs(env)["note"]


def test_bubble_right_click_menu_reads_copied_text(env, target):
    copy("This is read from the bubble menu. This came from a right click.")
    bub = json.loads(bolo(env, "status").stdout)["bubble"]
    right_click(*bub)
    menu = wait(lambda: json.loads(bolo(env, "status").stdout)["menu"], 4)
    assert menu and "Read copied text aloud" in menu[0]["label"], menu
    assert any("Open Janeman AI" in m["label"] for m in menu)
    _pointer_click(*menu[0]["center"])
    st = wait(lambda: (s := rs(env))["highlight"] == "This is read from the bubble menu." and s, 5)
    assert st and st["state"] in ("playing", "loading"), rs(env)


def test_stealth_hides_the_player_for_screenshots(env, target):
    assert rs(env)["visible"]
    assert bolo(env, "stealth", "on").returncode == 0
    assert rs(env)["opacity"] == 0.0
    bolo(env, "stealth", "off")
    assert rs(env)["opacity"] == 1.0


def test_close_button_stops_and_hides(env, target):
    _pointer_click(*rs(env)["buttons"]["close"])
    st = wait(lambda: not (s := rs(env))["visible"] and s, 3)
    assert st and st["state"] == "idle"


def test_hub_read_aloud_page_opens(env, target):
    bolo(env, "hub", "read")
    assert wait(lambda: json.loads(bolo(env, "status").stdout)["hub_visible"], 5)
    bolo(env, "hub", "close")


def test_real_online_voice_end_to_end(env, target):
    """No fake voice: Microsoft's Indian English voice through the daemon, 2.5x, to the end."""
    wait_for_quiet(10)
    bolo(env, "quit")
    wait(lambda: not Path(env[0]["BOLO_SOCKET"]).exists(), 5)
    time.sleep(0.3)
    e = {k: v for k, v in env[0].items() if k != "BOLO_TTS_FAKE"}
    subprocess.run([sys.executable, "-m", "bolo", "ping"], env=e, cwd=ROOT, capture_output=True, timeout=60)
    try:
        subprocess.run([sys.executable, "-m", "bolo", "read", "--text",
                        "Namaste! This is the real Indian English voice. It reads your answers while you follow along."],
                       env=e, cwd=ROOT, capture_output=True, timeout=30)
        st = wait(lambda: (s := rs(env)).get("state") == "playing" and s, 20)
        assert st, rs(env)
        assert st["error"] is None and st["notice"] is None
        bolo(env, "player", "speed", "2.5")
        st = wait(lambda: (s := rs(env))["state"] == "ended" and s, 20)
        assert st and st["done"] and st["duration"] > 4, rs(env)
        assert st["position"] == pytest.approx(st["duration"], abs=0.1)
    finally:
        bolo(env, "quit")
