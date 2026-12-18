"""Read aloud: text clean-up, background synthesis, and the player engine (no screen needed).

The player tests use a real GStreamer pipeline into `fakesink sync=true`, so playback runs in
real time and speed, seeking and pausing are measured, not assumed.
Real voices (internet + the Kokoro model): BOLO_TTS_REAL=1.
"""
import os
import random
import time

import numpy as np
import pytest

os.environ.setdefault("BOLO_TTS_SINK", "fakesink sync=true")

from bolo.speech import (SR, FakeVoice, Narration, is_hindi, prepare, speakable)  # noqa: E402
import gi  # noqa: E402
gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402


def sentences(text):
    d, s = prepare(text)
    return [x.text(d) for x in s]


# ------------------------------------------------------------------ text

def test_markdown_becomes_plain_sentences():
    md = ("## Summary\n\nI fixed the **login bug** in `auth.py`. See [the docs](https://x.org/a(b)) now.\n\n"
          "- Run the tests ✅\n- Then *restart*\n1. First\n2) Second\n\n> A quote here.\n---\n")
    got = sentences(md)
    assert got == ["Summary.", "I fixed the login bug in auth.py.", "See the docs now.", "Run the tests.",
                   "Then restart.", "1. First.", "2. Second.", "A quote here."]


def test_code_blocks_are_skipped_with_a_short_note():
    got = sentences("Do this:\n\n```bash\nnpm i\nnpm test\n```\n\nDone.")
    assert got == ["Do this:", "[bash code, 2 lines, skipped]", "Done."]
    assert speakable("[bash code, 2 lines, skipped]") == "bash code, 2 lines. Skipped."


def test_tables_are_read_row_by_row():
    got = sentences("| Engine | Cost |\n|---|:-:|\n| Edge | Free |\n")
    assert got == ["Engine, Cost.", "Edge, Free."]


def test_abbreviations_and_decimals_do_not_split():
    got = sentences("Use e.g. Python 3.12 here. Then Dr. Rao checks it, i.e. the doctor.")
    assert got == ["Use e.g. Python 3.12 here.", "Then Dr. Rao checks it, i.e. the doctor."]


def test_snake_case_is_not_italic():
    assert sentences("Set my_var_name to 1.") == ["Set my_var_name to 1."]


def test_short_sentences_merge_but_not_across_scripts():
    got = sentences("Ok. Done? Yes, this is a longer one. यह हिंदी का एक वाक्य है। Aur yeh Hinglish hai.")
    assert got[0] == "Ok. Done? Yes, this is a longer one."
    assert got[1] == "यह हिंदी का एक वाक्य है।" and is_hindi(got[1])
    assert not is_hindi(got[2])


def test_long_sentences_are_cut_at_commas():
    long = ", ".join(["this clause is a part of a very long sentence"] * 20) + "."
    got = sentences(long)
    assert len(got) > 1 and all(len(s) <= 320 for s in got)
    assert " ".join(got).replace("  ", " ") == long


def test_speakable_links_and_symbols():
    assert speakable("See https://github.com/x/y for more.") == "See link to github.com for more."
    assert speakable("Login → home, 2-3 days at 1920x1080 & more") == \
        "Login to home, 2 to 3 days at 1920 by 1080 and more"


def test_emoji_and_box_drawing_are_dropped():
    assert sentences("Great job 🎉🚀 ── really.") == ["Great job really."]


# ------------------------------------------------------------------ narration

def wait_for(pred, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


class Jittery(FakeVoice):
    """Finishes sentences out of order."""
    workers = 4

    def synth(self, text):
        time.sleep(random.uniform(0, 0.05))
        return super().synth(text)


def test_narration_keeps_sentence_order_with_parallel_workers():
    text = " ".join(f"This is sentence number {i} of the test." for i in range(25))
    n = Narration(text, Jittery())
    assert wait_for(lambda: n.done)
    assert len(n.starts) == 25 and n.starts == sorted(n.starts) and n.starts[0] == 0
    # each sentence is where its own tone is: lengths grow with the text, order is kept
    assert n.sentence_at(n.starts[7] + 10) == 7
    assert n.error is None and abs(n.estimate_total() - n.samples / SR) < 1e-6


class Broken:
    engine, workers = "edge", 2

    def synth(self, text):
        raise RuntimeError("no internet")


def test_online_failure_falls_back_to_offline_voice():
    n = Narration("First sentence is here. Second sentence is here too.", Broken(), fallback=FakeVoice())
    assert wait_for(lambda: n.done)
    assert n.error is None and n.samples > 0 and "offline" in n.notice


def test_failure_without_fallback_reports_error():
    n = Narration("A sentence that cannot be spoken.", Broken())
    assert wait_for(lambda: n.done)
    assert n.error and "no internet" in n.error and n.samples == 0


def test_cancel_stops_synthesis():
    n = Narration(" ".join(f"Sentence {i} is long enough to keep." for i in range(40)), FakeVoice(delay=0.05))
    time.sleep(0.12)
    n.cancel()
    time.sleep(0.2)
    got = len(n.starts)
    time.sleep(0.3)
    assert len(n.starts) == got < 40


# ------------------------------------------------------------------ player (real GStreamer, real time)

@pytest.fixture()
def player():
    from bolo.player import Player
    p = Player()
    yield p
    p.stop()


def run(seconds, p=None, until=None):
    from gi.repository import GLib
    ctx = GLib.MainContext.default()
    end = time.time() + seconds
    while time.time() < end:
        ctx.iteration(False)
        if until and until():
            return True
        time.sleep(0.003)
    return False


def load(p, text=None, voice=None):
    from gi.repository import GLib
    text = text or " ".join(f"Sentence number {i} is here and it is reasonably long." for i in range(30))
    n = Narration(text, voice or FakeVoice(), on_progress=lambda: GLib.idle_add(lambda: p.progress() or False))
    p.load(n)
    return n


def test_starts_playing_and_advances_in_real_time(player):
    load(player)
    assert run(5, until=lambda: player.state == "playing")
    a = player.position()
    run(1.5)
    assert 1.3 < player.position() - a < 1.7


@pytest.mark.parametrize("speed", [0.5, 1.5, 2.5])
def test_speed_changes_how_fast_audio_plays(player, speed):
    load(player)
    run(5, until=lambda: player.state == "playing")
    player.set_speed(speed)
    run(0.3)
    a, t = player.position(), time.time()
    run(2)
    rate = (player.position() - a) / (time.time() - t)
    assert abs(rate - speed) < 0.15, rate


def test_speed_is_limited_to_half_and_two_and_a_half(player):
    for _ in range(12):
        player.step_speed(1)
    assert player.speed == 2.5
    for _ in range(12):
        player.step_speed(-1)
    assert player.speed == 0.5


def test_skip_back_and_forward_five_seconds(player):
    n = load(player)
    run(10, until=lambda: n.done and player.state == "playing")
    player.seek(20)
    run(0.3)
    player.skip(-5)
    run(0.2)
    assert 15 <= player.position() < 15.6
    before = player.position()
    player.skip(5)
    assert player.position() == pytest.approx(before + 5, abs=0.05)
    run(0.2)
    assert before + 5 <= player.position() < before + 5.5
    player.skip(-60)
    run(0.2)
    assert player.position() < 0.6        # clamped at the start


def test_pause_holds_position_and_resume_continues(player):
    load(player)
    run(5, until=lambda: player.state == "playing")
    run(0.5)
    player.toggle()
    a = player.position()
    run(1)
    assert player.state == "paused" and abs(player.position() - a) < 0.05
    player.toggle()
    run(1)
    assert player.state == "playing" and player.position() - a > 0.8


def test_end_then_skip_back_replays_the_last_seconds(player):
    n = load(player, "A short text that ends soon. It has two sentences only.")
    player.set_speed(2.5)
    assert run(15, until=lambda: player.state == "ended")
    assert n.done and player.position() == pytest.approx(n.seconds_ready())
    player.skip(-3)
    run(0.3)
    assert player.state == "playing" and n.seconds_ready() - 3.1 < player.position()
    assert run(5, until=lambda: player.state == "ended")
    player.play()                              # ↻ starts over
    run(0.3)
    assert player.state == "playing" and player.position() < 1


def _pipe_state(p):
    return p.pipe.get_state(2 * Gst.SECOND)[1]


def test_audio_device_is_let_go_when_paused_or_finished(player, monkeypatch):
    """An open, idle stream can wedge Bluetooth earbuds (other apps go silent until they are
    reconnected), so pausing a while or reaching the end shuts the pipeline down."""
    import bolo.player as bp
    monkeypatch.setattr(bp, "RELEASE_AFTER", 0.5)
    player.set_speed(2.0)
    load(player)
    run(5, until=lambda: player.state == "playing")
    run(0.5)
    player.pause()
    a = player.position()
    run(1)
    assert player.released and _pipe_state(player) == Gst.State.NULL
    assert player.position() == pytest.approx(a, abs=0.05)
    player.skip(-1)                               # seeking while let go only moves the mark
    assert player.released and player.position() == pytest.approx(max(0, a - 1), abs=0.05)
    player.play()
    run(5, until=lambda: player.state == "playing")
    assert not player.released and player.speed == 2.0
    b = player.position()
    run(1)
    assert 1.6 < player.position() - b < 2.4         # resumes at 2x from where it was
    player.seek(player.duration() - 0.5)
    run(5, until=lambda: player.state == "ended")
    run(0.5)
    assert player.released and _pipe_state(player) == Gst.State.NULL
    player.skip(-2)                               # replay after the end reopens the device
    run(5, until=lambda: player.state == "playing")
    assert not player.released and _pipe_state(player) == Gst.State.PLAYING


def test_waits_for_slow_voice_then_resumes(player):
    v = FakeVoice(delay=1.0)
    v.workers = 1
    n = load(player, " ".join(f"Sentence number {i} is long." for i in range(10)), v)
    player.set_speed(2.5)
    states = []
    run(9, until=lambda: states.append(player.state) or False)
    assert "playing" in states and "loading" in states[states.index("playing"):]
    assert states.count("playing") > 1 or n.done      # it resumed after catching up
    # audio never plays past what exists
    assert player.position() <= n.seconds_ready() + 0.01


def test_seek_beyond_ready_audio_waits_then_goes_there(player):
    v = FakeVoice(delay=0.4)
    v.workers = 1
    n = load(player, " ".join(f"Sentence number {i} is long enough." for i in range(12)), v)
    run(5, until=lambda: player.state == "playing")
    player.seek(12)
    assert player.state == "loading"
    assert run(10, until=lambda: player.state == "playing" and player.position() >= 12)
    assert n.seconds_ready() >= 12


# ------------------------------------------------------------------ real voices

real = pytest.mark.skipif(os.environ.get("BOLO_TTS_REAL") != "1", reason="BOLO_TTS_REAL=1 (internet, models)")


def _f0(x):
    out = []
    for i in range(0, len(x) - 1024, 512):
        w = x[i:i + 1024]
        if np.sqrt((w ** 2).mean()) < 0.02:
            continue
        c = np.correlate(w, w, "full")[1023:]
        lo, hi = SR // 400, SR // 70
        k = lo + int(np.argmax(c[lo:hi]))
        if c[k] > 0.3 * c[0]:
            out.append(SR / k)
    return float(np.median(out))


@real
@pytest.mark.parametrize("vid", ["janeman", "professional", "neerja", "prabhat", "offline-f"])
def test_real_voice_speaks(vid):
    from bolo.speech import make_voice
    v = make_voice(vid)
    pcm = v.synth("Hello, this is Janeman reading your answer aloud.")
    assert 1.5 < len(pcm) / SR < 8 and np.abs(pcm).max() > 0.1
    hindi = v.synth("नमस्ते, आज का काम हो गया है।")       # Devanagari goes to a native Hindi voice
    assert 1.0 < len(hindi) / SR < 8 and np.abs(hindi).max() > 0.1


@real
def test_real_voice_keeps_pitch_at_double_speed(tmp_path):
    """Records the player's own output at 1x and 2x: half as long, same voice pitch."""
    import subprocess
    import sys
    import wave
    code = (
        "import os,sys,time\n"
        "from gi.repository import GLib\n"
        "from bolo.player import Player\n"
        "from bolo.speech import Narration, make_voice\n"
        "p=Player(); p.speed=float(sys.argv[1])\n"
        "n=Narration('This sentence checks that the voice keeps its pitch when it is faster.', make_voice('neerja'),"
        " on_progress=lambda: GLib.idle_add(lambda: p.progress() or False))\n"
        "p.load(n); c=GLib.MainContext.default(); t=time.time()\n"
        "while p.state!='ended' and time.time()-t<60: c.iteration(False); time.sleep(0.002)\n"
        "p.stop()\n")
    lens, f0 = {}, {}
    for speed in ("1.0", "2.0"):
        out = tmp_path / f"o{speed}.wav"
        env = dict(os.environ, BOLO_TTS_SINK=f"audio/x-raw,rate={SR},channels=1,format=S16LE ! wavenc ! "
                                             f"filesink location={out}")
        subprocess.run([sys.executable, "-c", code, speed], env=env, check=True, timeout=90,
                       cwd=os.path.dirname(os.path.dirname(__file__)))
        w = wave.open(str(out))
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        lens[speed], f0[speed] = len(x) / SR, _f0(x)
    assert lens["2.0"] == pytest.approx(lens["1.0"] / 2, rel=0.05)
    assert f0["2.0"] == pytest.approx(f0["1.0"], rel=0.08)
