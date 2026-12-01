"""End-to-end: real daemon, real pop-up, real keystrokes into a real window.

It types into whatever has keyboard focus, so it only runs with BOLO_E2E=1
and only types after confirming its own target window is focused.
Run through tests/run_e2e.sh (which cleans the environment).
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
pytestmark = pytest.mark.skipif(os.environ.get("BOLO_E2E") != "1",
                                reason="run through tests/run_isolated.sh (types into the focused window)")


def idle_ms():
    """Milliseconds since the last real (or injected) input, from GNOME."""
    if os.environ.get("BOLO_ISOLATED"):
        return 10 ** 9
    out = subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                          "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                          "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"],
                         capture_output=True, text=True, timeout=5).stdout
    return int(out.split()[1].rstrip(",)")) if out else 10 ** 9


def wait_for_quiet(seconds=30, max_wait=1800):
    """These tests type for real; don't start while someone is using the computer."""
    if os.environ.get("BOLO_ISOLATED"):
        return  # invisible session: nobody else is using its keyboard
    end = time.time() + max_wait
    while time.time() < end:
        if idle_ms() > seconds * 1000:
            return
        time.sleep(2)
    pytest.skip("the computer is in use; not typing into it")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("bolo")
    (tmp / "config").mkdir()
    (tmp / "config" / "config.json").write_text(json.dumps({"sounds": False, "insert_mode": os.environ.get("BOLO_TEST_INSERT", "type")}))
    e = dict(os.environ, BOLO_SOCKET=str(tmp / "bolo.sock"), BOLO_DATA_DIR=str(tmp / "data"),
             BOLO_CONFIG_DIR=str(tmp / "config"), BOLO_AUDIO_SPEED="2", BOLO_AUDIO_TAIL="0.5")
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


def bolo(env, *args, audio=None):
    e = dict(env[0])
    if audio:
        e["BOLO_AUDIO_FILE"] = str(FIX / audio)
    r = subprocess.run([sys.executable, "-m", "bolo", *args], env=e, cwd=ROOT, capture_output=True, text=True, timeout=60)
    return r


def status(env):
    return json.loads(bolo(env, "status").stdout)


def tstate(target):
    return json.loads(target[1].read_text())


def wait(pred, timeout=20, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def config(env, **kv):
    path = Path(env[0]["BOLO_CONFIG_DIR"]) / "config.json"
    cfg = json.loads(path.read_text())
    cfg.update(kv)
    path.write_text(json.dumps(cfg))


PHASES = []


def phase(name):
    PHASES.append((round(time.time(), 2), name))


def dictate(env, target, audio, play_secs, start_cmd="start", stop_cmd="stop"):
    """Start, let the clip play, check focus, stop, wait for the result."""
    wait_for_quiet(30)
    phase(f"dictate {audio}")
    target[0].send_signal(signal.SIGUSR1)
    # The daemon reads BOLO_AUDIO_FILE at start; restart it so each clip is its own "mic"
    bolo(env, "quit")
    wait(lambda: not Path(env[0]["BOLO_SOCKET"]).exists(), 5)
    time.sleep(0.3)
    phase("quit done")
    r = bolo(env, start_cmd, audio=audio)
    phase("started")
    assert r.returncode == 0, r.stderr
    s = wait(lambda: (st := status(env))["state"] == "listening" and st)
    assert s and s["popup_visible"] and s["popup_status"] == "Listening"
    previews = []
    end = time.time() + play_secs
    while time.time() < end:
        previews.append(status(env)["popup_text"])
        time.sleep(0.25)
    if idle_ms() < play_secs * 1000 - 500:
        bolo(env, "cancel")
        pytest.skip("someone used the keyboard/mouse while listening; cancelled instead of typing")
    assert tstate(target)["focused"], "target lost focus while listening; refusing to type"
    phase("stopping")
    bolo(env, stop_cmd)
    phase("stop sent")
    done = wait(lambda: (st := status(env))["state"] == "idle" and st, 30)
    assert done
    time.sleep(0.4)
    return done, previews


def test_user_phrase_typed_into_focused_window(env, target):
    lost_before = tstate(target)["focus_lost"]
    done, previews = dictate(env, target, "tum.wav", 2.5)
    assert done["last"]["status"] == "inserted", done
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "
    # live preview showed the words before stopping
    assert any("tum kya" in p.lower() for p in previews), previews
    # the pop-up never took focus away from the target
    assert tstate(target)["focus_lost"] == lost_before


def test_spoken_scratch_that_is_applied(env, target):
    done, previews = dictate(env, target, "del_scratch.wav", 4)
    assert tstate(target)["text"] == "I will meet you on Tuesday ", (done, previews)


def test_spoken_hindi_delete_command(env, target):
    done, _ = dictate(env, target, "del_hi.wav", 4)
    assert tstate(target)["text"] == "Mujhe coffee chahiye ", done


def test_only_one_bolo_can_run(env, target):
    assert status(env)["ok"]
    r = subprocess.run([sys.executable, "-m", "bolo", "daemon"], env=env[0], cwd=ROOT,
                       capture_output=True, text=True, timeout=30)
    assert "another Bolo is already running" in r.stderr
    assert status(env)["ok"], "the first Bolo must keep running"


def test_popup_is_large_and_scrolls(env, target):
    wait_for_quiet(30)
    config(env, insert_mode="clipboard")
    bolo(env, "quit")
    time.sleep(0.5)
    e = dict(env[0], BOLO_AUDIO_FILE=str(FIX / "marathon.wav"), BOLO_AUDIO_SPEED="3")
    subprocess.run([sys.executable, "-m", "bolo", "start"], env=e, cwd=ROOT, timeout=60)
    # wait for the text to get long (a busy computer decodes slower), instead of assuming 12 s is enough
    st = wait(lambda: next((s for s in [status(env)] if len(s["popup_text"]) > 300), None), 45) or status(env)
    bolo(env, "cancel")
    config(env, insert_mode=os.environ.get("BOLO_TEST_INSERT", "type"))
    w, h = st["popup_size"]
    assert w >= 760 and h >= 150, st["popup_size"]
    assert len(st["popup_text"]) > 300  # long text is kept whole and scrolls, not cut off


def test_with_start_sound_on(env, target):
    """The chime plays first and the mic opens 0.25 s later; dictation must still work."""
    config(env, sounds=True)
    try:
        done, _ = dictate(env, target, "tum.wav", 3)
    finally:
        config(env, sounds=False)
    assert done["last"]["status"] == "inserted", done
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "


def test_toggle_twice_like_the_hotkey(env, target):
    done, _ = dictate(env, target, "mixed.wav", 4.5, "toggle", "toggle")
    text = tstate(target)["text"]
    assert done["last"]["status"] == "inserted"
    assert text.startswith("Mujhe kal ki meeting ke liye presentation ready karni hai"), (text, tstate(target)["lost_at"], PHASES)


def test_voice_commands_new_line_and_press_enter(env, target):
    done, _ = dictate(env, target, "cmd.wav", 3.5)
    text = tstate(target)["text"]
    # "new line" became a line break and "press enter" pressed Return at the end
    assert text.lower().startswith("hello") and text.endswith("\nThe build is ready\n"), (text, done)
    assert "new line" not in text.lower() and "enter" not in text.lower()


def test_cancel_types_nothing(env, target):
    wait_for_quiet(30)
    target[0].send_signal(signal.SIGUSR1)
    bolo(env, "quit")
    time.sleep(0.5)
    bolo(env, "start", audio="english.wav")
    wait(lambda: status(env)["state"] == "listening")
    time.sleep(1.5)
    bolo(env, "cancel")
    st = wait(lambda: (s := status(env))["state"] == "idle" and s)
    time.sleep(1)
    assert st["last"]["status"] == "cancelled"
    assert tstate(target)["text"] == ""


def test_silence_types_nothing(env, target, tmp_path):
    import wave
    silent = tmp_path / "silence.wav"
    with wave.open(str(silent), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000 * 2)
    target[0].send_signal(signal.SIGUSR1)
    bolo(env, "quit")
    time.sleep(0.5)
    e = dict(env[0], BOLO_AUDIO_FILE=str(silent))
    subprocess.run([sys.executable, "-m", "bolo", "start"], env=e, cwd=ROOT, timeout=60)
    time.sleep(1.5)
    bolo(env, "stop")
    st = wait(lambda: (s := status(env))["state"] == "idle" and s)
    assert st["last"]["status"] == "no_text"
    time.sleep(0.5)
    assert tstate(target)["text"] == ""


def test_snippet_with_unicode_uses_paste_and_restores_clipboard(env, target):
    lost = tstate(target)["focus_lost"]
    from bolo.store import Store
    Store(Path(env[0]["BOLO_DATA_DIR"]) / "bolo.db").add_entry("tum kya kar rahe ho", "Café ☕ time?", snippet=True)
    subprocess.run(["wl-copy", "previous clipboard"], timeout=5)
    done, _ = dictate(env, target, "tum.wav", 2.5)
    assert tstate(target)["text"] == "Café ☕ time? ", done
    # pasting must not blink focus away from the target (wl-copy would)
    assert tstate(target)["focus_lost"] == lost + 1, "only the wl-copy above may move focus"
    clip = subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, timeout=5).stdout
    assert clip == "previous clipboard"
    Store(Path(env[0]["BOLO_DATA_DIR"]) / "bolo.db").delete_entry(
        Store(Path(env[0]["BOLO_DATA_DIR"]) / "bolo.db").entries(True)[0]["id"])


def test_auto_stop_after_silence(env, target):
    wait_for_quiet(30)
    config(env, auto_stop_silence=2)
    target[0].send_signal(signal.SIGUSR1)
    bolo(env, "quit")
    time.sleep(0.5)
    bolo(env, "start", audio="tum.wav")
    t0 = time.time()
    st = None
    while time.time() - t0 < 15:
        if idle_ms() < (time.time() - t0) * 1000 - 300:
            bolo(env, "cancel")
            config(env, auto_stop_silence=0)
            pytest.skip("someone used the computer; cancelled before auto-stop could type")
        s = status(env)
        if s["state"] == "idle" and s.get("last"):
            st = s
            break
        time.sleep(0.2)
    config(env, auto_stop_silence=0)
    assert st and st["last"]["status"] == "inserted"
    time.sleep(0.4)
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "


def _pointer_click(x, y, drag_to=None, hover=0.2):
    """Moves the real pointer to (x, y) via Mutter remote desktop and left-clicks
    (or presses, drags to drag_to, and releases)."""
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    rd = "org.gnome.Mutter.RemoteDesktop"

    def call(path, iface, m, args=None):
        return bus.call_sync(rd, path, iface, m, args, None, 0, 5000, None)
    sp = call("/org/gnome/Mutter/RemoteDesktop", rd, "CreateSession").unpack()[0]
    S = rd + ".Session"
    call(sp, S, "Start")
    time.sleep(0.3)  # a just-created virtual pointer can drop its first events
    try:
        # slam into the top-left corner, then move by the target offset
        for _ in range(4):
            call(sp, S, "NotifyPointerMotionRelative", GLib.Variant("(dd)", (-5000.0, -5000.0)))
        call(sp, S, "NotifyPointerMotionRelative", GLib.Variant("(dd)", (float(x), float(y))))
        time.sleep(hover)
        call(sp, S, "NotifyPointerButton", GLib.Variant("(ib)", (0x110, True)))
        if drag_to:
            steps = 10
            for _ in range(steps):
                call(sp, S, "NotifyPointerMotionRelative",
                     GLib.Variant("(dd)", ((drag_to[0] - x) / steps, (drag_to[1] - y) / steps)))
                time.sleep(0.03)
            time.sleep(0.1)
        call(sp, S, "NotifyPointerButton", GLib.Variant("(ib)", (0x110, False)))
    finally:
        call(sp, S, "Stop")


def test_clicking_done_button_types_without_stealing_focus(env, target):
    wait_for_quiet(30)
    target[0].send_signal(signal.SIGUSR1)
    bolo(env, "quit")
    time.sleep(0.5)
    assert wait(lambda: tstate(target)["focused"], 3) or pytest.skip("target not focused; skipping click test")
    lost = tstate(target)["focus_lost"]
    bolo(env, "start", audio="tum.wav")
    st = wait(lambda: (s := status(env))["state"] == "listening" and s.get("done_button") and s)
    time.sleep(2.5)
    x, y = status(env)["done_button"]
    _pointer_click(x, y)
    st = wait(lambda: (s := status(env))["state"] == "idle" and s.get("last") and s, 15)
    assert st and st["last"]["status"] == "inserted", st
    time.sleep(0.4)
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "
    assert tstate(target)["focus_lost"] == lost, "clicking the pop-up moved keyboard focus"


def _fresh_daemon(env, audio):
    bolo(env, "quit")
    wait(lambda: not Path(env[0]["BOLO_SOCKET"]).exists(), 5)
    time.sleep(0.3)
    e = dict(env[0], BOLO_AUDIO_FILE=str(FIX / audio))
    subprocess.run([sys.executable, "-m", "bolo", "ping"], env=e, cwd=ROOT, capture_output=True, timeout=60)


def test_bubble_tap_to_start_and_stop(env, target):
    wait_for_quiet(30)
    target[0].send_signal(signal.SIGUSR1)
    _fresh_daemon(env, "tum.wav")
    st = status(env)
    assert st["bubble"], "floating button not shown"
    lost = tstate(target)["focus_lost"]
    _pointer_click(*st["bubble"])
    assert wait(lambda: (s := status(env))["state"] == "listening" and s["bubble_state"] == "listening", 5)
    time.sleep(2.5)
    if idle_ms() < 2000:
        bolo(env, "cancel")
        pytest.skip("computer in use")
    _pointer_click(*status(env)["bubble"])
    st = wait(lambda: (s := status(env))["state"] == "idle" and s.get("last") and s, 15)
    assert st, (status(env), (Path(env[0]["BOLO_DATA_DIR"]) / "bolo.log").read_text()[-2000:])
    assert st["last"]["status"] == "inserted" and st["bubble_state"] == "idle", st
    time.sleep(0.4)
    assert tstate(target)["text"] == "Tum kya kar rahe ho? "
    assert tstate(target)["focus_lost"] == lost, "tapping the bubble moved keyboard focus"


def test_bubble_drag_moves_it_without_starting(env, target):
    wait_for_quiet(30)
    before = status(env)["bubble"]
    dest = [before[0] - 300, before[1] - 120]
    _pointer_click(*before, drag_to=dest)
    time.sleep(0.5)
    st = status(env)
    assert st["state"] == "idle", "dragging must not start dictation"
    assert abs(st["bubble"][0] - dest[0]) <= 3 and abs(st["bubble"][1] - dest[1]) <= 3, (before, st["bubble"])
    saved = json.loads((Path(env[0]["BOLO_CONFIG_DIR"]) / "config.json").read_text())["bubble_pos"]
    assert saved and abs(saved[0] + 30 - dest[0]) <= 3
    # position survives a restart
    bolo(env, "quit")
    time.sleep(0.8)
    bolo(env, "ping")
    assert status(env)["bubble"] == st["bubble"]


def test_copy_button_copies_text(env, target):
    wait_for_quiet(30)
    config(env, insert_mode="clipboard")
    _fresh_daemon(env, "mixed.wav")
    bolo(env, "start")
    time.sleep(4)
    bolo(env, "stop")
    st = wait(lambda: (s := status(env))["state"] == "idle" and s.get("last") and s, 15)
    config(env, insert_mode=os.environ.get("BOLO_TEST_INSERT", "type"))
    assert st["popup_visible"] and st["copy_button"]
    subprocess.run(["wl-copy", "something else"], timeout=5)
    time.sleep(0.3)
    _pointer_click(*status(env)["copy_button"])
    time.sleep(0.5)
    clip = subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, timeout=5).stdout
    assert clip.startswith("Mujhe kal ki meeting ke liye presentation"), clip
    # hovering keeps the result open past its 5 s timer
    time.sleep(5.5)
    assert status(env)["popup_visible"], "result closed while the pointer was over it"


def test_history_and_hub(env, target):
    from bolo.store import Store
    rows = Store(Path(env[0]["BOLO_DATA_DIR"]) / "bolo.db").history()
    statuses = {r["status"] for r in rows}
    assert {"cancelled", "no_text"} <= statuses
    assert any(r["final_text"] == "Tum kya kar rahe ho?" for r in rows)
    bolo(env, "hub")
    assert wait(lambda: status(env)["hub_visible"], 5)
    # opening the Hub took focus; closing it gives focus back to the app for the later tests
    bolo(env, "hub", "close")
    assert wait(lambda: not status(env)["hub_visible"], 5)
    assert wait(lambda: tstate(target)["focused"], 5), "focus did not return after closing the Hub"
    target[0].send_signal(signal.SIGUSR1)


def _keys(*combos):
    """Presses keys on the virtual keyboard. Each combo is a string of characters to type,
    or a tuple of keysym names pressed together, e.g. ("Control_L", "a")."""
    from gi.repository import Gdk, Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    rd = "org.gnome.Mutter.RemoteDesktop"

    def call(path, iface, m, args=None):
        return bus.call_sync(rd, path, iface, m, args, None, 0, 5000, None)
    sp = call("/org/gnome/Mutter/RemoteDesktop", rd, "CreateSession").unpack()[0]
    S = rd + ".Session"
    call(sp, S, "Start")
    time.sleep(0.3)

    def key(sym, down):
        call(sp, S, "NotifyKeyboardKeysym", GLib.Variant("(ub)", (sym, down)))
    try:
        for c in combos:
            if isinstance(c, tuple):
                syms = [Gdk.keyval_from_name(n) for n in c]
                for s in syms:
                    key(s, True)
                time.sleep(0.05)
                for s in reversed(syms):
                    key(s, False)
            else:
                for ch in c:
                    s = Gdk.unicode_to_keyval(ord(ch))
                    key(s, True)
                    key(s, False)
                    time.sleep(0.02)
            time.sleep(0.15)
    finally:
        call(sp, S, "Stop")


def _focus_target(env, target):
    wait_for_quiet(30)
    target[0].send_signal(signal.SIGUSR1)
    assert wait(lambda: tstate(target)["focused"], 5), "target not focused"


def test_edit_button_then_fix_words_and_insert(env, target):
    _fresh_daemon(env, "tum.wav")
    _focus_target(env, target)
    bolo(env, "start")
    assert wait(lambda: (s := status(env))["state"] == "listening" and s.get("edit_button"))
    time.sleep(2.5)
    _pointer_click(*status(env)["edit_button"])
    st = wait(lambda: (s := status(env))["editor_visible"] and s["editor_text"] and s, 20)
    assert st and st["state"] == "editing", st
    assert st["editor_text"] == "Tum kya kar rahe ho?", st["editor_text"]
    assert tstate(target)["text"] == "", "text was typed before editing"
    assert wait(lambda: status(env)["editor_focused"], 5), "the editor did not get the keyboard"
    _keys(("Control_L", "a"), "Bolo bahut accha hai", ("Control_L", "Return"))
    st = wait(lambda: (s := status(env))["state"] == "idle" and s["last"].get("edited") and s, 15)
    assert st and st["last"]["status"] == "inserted" and not st["editor_visible"], st
    assert wait(lambda: tstate(target)["text"] == "Bolo bahut accha hai", 5), tstate(target)
    assert tstate(target)["focused"], "focus did not come back to the app"


def test_clicking_a_word_opens_the_editor_there(env, target):
    _fresh_daemon(env, "tum.wav")
    _focus_target(env, target)
    bolo(env, "start")
    st = wait(lambda: (s := status(env))["state"] == "listening" and len(s["word_centers"]) >= 4 and s, 20)
    assert st, "live text never showed four words"
    _pointer_click(*st["word_centers"][2])          # "kar"
    st = wait(lambda: (s := status(env))["editor_visible"] and s["editor_text"] and s, 20)
    assert st["editor_text"][st["editor_cursor"]:].startswith("kar"), (st["editor_text"], st["editor_cursor"])
    _keys("abhi ")
    _keys(("Control_L", "Return"))
    assert wait(lambda: tstate(target)["text"] == "Tum kya abhi kar rahe ho?", 15), tstate(target)


def test_escape_in_editor_types_nothing(env, target):
    _fresh_daemon(env, "tum.wav")
    _focus_target(env, target)
    bolo(env, "start")
    assert wait(lambda: status(env)["state"] == "listening")
    time.sleep(2.5)
    bolo(env, "edit")
    assert wait(lambda: status(env)["editor_focused"], 20)
    _keys(("Escape",))
    st = wait(lambda: (s := status(env))["state"] == "idle" and not s["editor_visible"] and s, 10)
    assert st and st["last"]["status"] == "cancelled", st
    time.sleep(0.5)
    assert tstate(target)["text"] == ""
    assert wait(lambda: tstate(target)["focused"], 5)


def _online_daemon(env, fake, audio="tum.wav"):
    bolo(env, "quit")
    wait(lambda: not Path(env[0]["BOLO_SOCKET"]).exists(), 5)
    time.sleep(0.3)
    e = dict(env[0], BOLO_AUDIO_FILE=str(FIX / audio), BOLO_GROQ_API=fake.url, BOLO_GROQ_KEY="gsk_test")
    subprocess.run([sys.executable, "-m", "bolo", "ping"], env=e, cwd=ROOT, capture_output=True, timeout=60)


def test_online_engine_text_is_typed(env, target):
    from fake_groq import FakeGroq
    fake = FakeGroq()
    fake.llm_text = "Tum abhi kya kar rahe ho?"     # differs from the offline text on purpose
    try:
        _online_daemon(env, fake)
        _focus_target(env, target)
        bolo(env, "start")
        assert wait(lambda: status(env)["state"] == "listening")
        time.sleep(2.5)
        bolo(env, "stop")
        st = wait(lambda: (s := status(env))["state"] == "idle" and s.get("last") and s, 30)
        assert st["last"]["engine"] == "online", st["last"]
        assert wait(lambda: tstate(target)["text"] == "Tum abhi kya kar rahe ho? ", 5), tstate(target)
        assert fake.paths() == ["transcriptions", "completions"]
    finally:
        fake.close()


def test_online_failure_types_offline_text(env, target):
    from fake_groq import FakeGroq
    fake = FakeGroq()
    fake.status = 429
    try:
        _online_daemon(env, fake)
        _focus_target(env, target)
        bolo(env, "start")
        assert wait(lambda: status(env)["state"] == "listening")
        time.sleep(2.5)
        bolo(env, "stop")
        st = wait(lambda: (s := status(env))["state"] == "idle" and s.get("last") and s, 30)
        assert st["last"]["engine"] == "offline (online failed)", st["last"]
        assert st["popup_status"] == "Done ✓ (offline)"
        assert wait(lambda: tstate(target)["text"] == "Tum kya kar rahe ho? ", 5), tstate(target)
    finally:
        fake.close()


def test_click_word_in_finished_result_types_it_again(env, target):
    _fresh_daemon(env, "tum.wav")
    _focus_target(env, target)
    bolo(env, "start")
    assert wait(lambda: status(env)["state"] == "listening")
    time.sleep(2.5)
    bolo(env, "stop")
    st = wait(lambda: (s := status(env))["state"] == "idle" and s["popup_visible"] and s["word_centers"] and s, 20)
    assert st, status(env)
    assert wait(lambda: tstate(target)["text"] == "Tum kya kar rahe ho? ", 5)
    target[0].send_signal(signal.SIGUSR1)                     # clear, so only the re-typed text remains
    _pointer_click(*st["word_centers"][0])
    st = wait(lambda: (s := status(env))["editor_visible"] and s["editor_focused"] and s, 10)
    assert st and st["editor_text"].startswith("Tum kya"), st
    _keys(("Control_L", "Return"))
    assert wait(lambda: tstate(target)["text"] == "Tum kya kar rahe ho?", 10), tstate(target)


def test_undo_erases_the_last_dictation(env, target):
    done, _ = dictate(env, target, "tum.wav", 2.5)
    assert done["last"]["status"] == "inserted"
    assert tstate(target)["text"].endswith("Tum kya kar rahe ho? ")
    before = tstate(target)["text"][: -len("Tum kya kar rahe ho? ")]
    r = bolo(env, "undo")
    assert r.returncode == 0, r.stdout + r.stderr
    assert wait(lambda: tstate(target)["text"] == before, 5), tstate(target)
    assert bolo(env, "undo").returncode != 0, "a second undo must refuse: nothing left to undo"


def test_undo_raw_restores_the_untouched_transcript(env, target):
    done, _ = dictate(env, target, "tum.wav", 2.5)
    raw = done["last"]["raw"].strip()
    assert done["last"]["status"] == "inserted"
    base = tstate(target)["text"][: -len(done["last"]["text"])]
    assert bolo(env, "undo", "raw").returncode == 0
    assert wait(lambda: tstate(target)["text"].startswith(base) and tstate(target)["text"][len(base):].strip() == raw, 5), \
        (tstate(target), raw)


def test_editor_fix_is_learned_but_a_rewrite_is_not(env, target):
    import sqlite3
    db = Path(env[0]["BOLO_DATA_DIR"]) / "bolo.db"

    def entries():
        with sqlite3.connect(db) as c:
            return {r[0] for r in c.execute("select phrase from dictionary")}

    _fresh_daemon(env, "tum.wav")
    _focus_target(env, target)
    bolo(env, "start")
    assert wait(lambda: (s := status(env))["state"] == "listening" and s.get("edit_button"))
    time.sleep(2.5)
    _pointer_click(*status(env)["edit_button"])
    assert wait(lambda: (s := status(env))["editor_visible"] and s["editor_text"] and s, 20)
    _keys(("Control_L", "a"), "Tum kya kar Rahul ho?", ("Control_L", "Return"))
    assert wait(lambda: (s := status(env))["state"] == "idle" and s["last"].get("edited") and s, 15)
    assert wait(lambda: "Rahul" in entries(), 5), entries()

    _fresh_daemon(env, "tum.wav")
    _focus_target(env, target)
    bolo(env, "start")
    assert wait(lambda: (s := status(env))["state"] == "listening" and s.get("edit_button"))
    time.sleep(2.5)
    _pointer_click(*status(env)["edit_button"])
    assert wait(lambda: (s := status(env))["editor_visible"] and s["editor_text"] and s, 20)
    _keys(("Control_L", "a"), "Completely different sentence now", ("Control_L", "Return"))
    assert wait(lambda: (s := status(env))["state"] == "idle" and s["last"].get("edited") and s, 15)
    time.sleep(0.5)
    assert entries() == {"Rahul"}, entries()


def test_opening_settings_never_rewrites_the_config_file(env, target):
    """Opening a settings page must not save anything: a hand edit (or `bolo engine`) would be lost."""
    path = Path(env[0]["BOLO_CONFIG_DIR"]) / "config.json"
    _fresh_daemon(env, "tum.wav")
    config(env, style="formal")              # changed on disk behind the running daemon's back
    before = path.read_text()
    bolo(env, "hub", "settings")
    assert wait(lambda: status(env)["hub_visible"], 10)
    time.sleep(1.0)
    bolo(env, "hub", "close")
    assert path.read_text() == before, "opening Settings rewrote the config file"
    config(env, style="casual")


def test_long_silence_says_the_microphone_is_silent(env, target, tmp_path):
    """A dead microphone must be named, not fail silently (a wrong mic setting once did this)."""
    import wave
    silent = tmp_path / "silence5.wav"
    with wave.open(str(silent), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000 * 6)
    target[0].send_signal(signal.SIGUSR1)
    bolo(env, "quit")
    time.sleep(0.5)
    e = dict(env[0], BOLO_AUDIO_FILE=str(silent))
    subprocess.run([sys.executable, "-m", "bolo", "start"], env=e, cwd=ROOT, timeout=60)
    time.sleep(4.5)
    bolo(env, "stop")
    st = wait(lambda: (s := status(env))["state"] == "idle" and s["popup_visible"] and s, 20)
    assert st and st["last"]["status"] == "no_text", st
    assert st["popup_status"] == "No sound from the microphone", st["popup_status"]
    assert "Settings" in st["popup_text"]
    assert tstate(target)["text"] == ""


def _region_diff(a, b, center, half=24):
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "region_probe.py"), str(a), str(b),
                        str(center[0] - half), str(center[1] - half), str(2 * half), str(2 * half)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return float(r.stdout.strip())


def test_screenshot_leaves_the_floating_button_out(env, target, tmp_path):
    """Pixels where the Bolo button sits: a normal screenshot shows it, `bolo screenshot` does not,
    and the button is back afterwards."""
    bolo(env, "quit")
    wait(lambda: not Path(env[0]["BOLO_SOCKET"]).exists(), 5)
    bolo(env, "hub", "close")                        # starts the daemon, with the floating button
    st = wait(lambda: (s := status(env)).get("bubble") and s, 40)
    assert st, "no floating button"
    center = st["bubble"]
    time.sleep(1.5)

    def shot(name, *extra):
        p = tmp_path / name
        r = bolo(env, "screenshot", "screen", "--out", str(p), *extra)
        assert r.returncode == 0 and p.exists(), (r.stdout, r.stderr)
        return p

    normal = shot("normal.png", "--no-hide")
    hidden = shot("hidden.png")
    assert status(env)["bubble_state"] == "idle" and wait(lambda: status(env).get("bubble"), 5), "button did not come back"
    again = shot("again.png", "--no-hide")
    bolo(env, "bubble", "off")
    time.sleep(1.0)
    bare = shot("bare.png", "--no-hide")             # the desktop with no button at all
    bolo(env, "bubble", "on")
    shown = _region_diff(normal, bare, center)
    assert shown > 4, f"control failed: the button is not visible in a normal screenshot ({shown})"
    assert _region_diff(hidden, bare, center) < 1.0, "the button is in the screenshot taken with `bolo screenshot`"
    assert _region_diff(again, bare, center) > 4, "the button did not come back after the screenshot"


def test_kunji_screenshot_key_also_leaves_the_floating_button_out(env, target, tmp_path):
    """Your screenshot shortcut runs `kunji --screenshot`; Kunji must get Bolo out of the picture too."""
    import glob
    kunji = Path.home() / ".local" / "bin" / "kunji"
    if not kunji.exists():
        pytest.skip("Kunji is not installed")
    bolo(env, "quit")
    wait(lambda: not Path(env[0]["BOLO_SOCKET"]).exists(), 5)
    bolo(env, "hub", "close")
    st = wait(lambda: (s := status(env)).get("bubble") and s, 40)
    assert st
    center = st["bubble"]
    time.sleep(1.5)
    pics = tmp_path / "pics"
    pics.mkdir()
    cfgdir = tmp_path / "xdgconfig"          # Kunji finds the Pictures folder here, never in the real one
    cfgdir.mkdir()
    (cfgdir / "user-dirs.dirs").write_text(f'XDG_PICTURES_DIR="{pics}"\n')
    kenv = dict(env[0], XDG_CONFIG_HOME=str(cfgdir), XDG_PICTURES_DIR=str(pics))
    normal = tmp_path / "normal.png"
    assert bolo(env, "screenshot", "screen", "--out", str(normal), "--no-hide").returncode == 0
    r = subprocess.run([str(kunji), "--screenshot=screen"], env=kenv, capture_output=True, text=True, timeout=40)
    files = wait(lambda: glob.glob(str(pics / "**" / "*.png"), recursive=True), 25) or []
    assert len(files) == 1, (r.stdout, r.stderr, files)
    time.sleep(1.5)                          # Bolo comes back right after the shot is saved
    bolo(env, "bubble", "off")
    time.sleep(1.0)
    bare = tmp_path / "bare.png"
    assert bolo(env, "screenshot", "screen", "--out", str(bare), "--no-hide").returncode == 0
    bolo(env, "bubble", "on")
    assert _region_diff(normal, bare, center) > 4, "control failed: button not visible normally"
    assert _region_diff(files[0], bare, center) < 1.0, "the button is in the Kunji screenshot"
    assert wait(lambda: status(env).get("bubble"), 5), "the button did not come back"
