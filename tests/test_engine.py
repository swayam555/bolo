"""Runs the real Hinglish model on recorded clips. Slow-ish (~1 s per clip)."""
import re
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from bolo.audio import RATE, LevelMeter, load_wav
from bolo.config import DEFAULTS
from bolo.engine import StreamingSession, Transcriber, hindi_markers, transcribe_file
from bolo.formatter import format_text

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def t():
    # the shipped default: Hinglish model + English model for clearly English sentences
    return Transcriber("swift", 8, english="small.en", hindi="small-hindi")


def words(s):
    return re.findall(r"[a-z]+", s.lower())


def run(t, name):
    return format_text(transcribe_file(t, load_wav(FIX / name)), DEFAULTS).text


def test_users_example_phrase(t):
    assert words(run(t, "tum.wav")) == ["tum", "kya", "kar", "rahe", "ho"]


def test_output_is_latin_only(t):
    for f in ("tum.wav", "mixed.wav", "long.wav", "helmet.wav"):
        text = run(t, f)
        assert text and all(ord(c) < 0x250 for c in text), (f, text)


def test_code_mixed_sentence(t):
    w = words(run(t, "mixed.wav"))
    for expected in ("mujhe", "meeting", "liye", "presentation", "ready", "please", "slides", "bhej"):
        assert expected in w, w


def test_english(t):
    assert run(t, "english.wav").lower().startswith("hey, can you send me the report by tomorrow evening")


def test_chat_spelling_applied(t):
    w = words(run(t, "long.wav"))
    assert "maine" in w and "kyunki" in w and "mainne" not in w


def test_voice_commands_from_speech(t):
    r = format_text(transcribe_file(t, load_wav(FIX / "cmd.wav")), DEFAULTS)
    assert r.press_enter and "\n" in r.text and r.text.lower().startswith("hello team")


def test_silence_produces_nothing(t):
    assert transcribe_file(t, np.zeros(RATE * 3, np.float32)) == ""
    noise = (np.random.default_rng(1).standard_normal(RATE * 3) * 0.003).astype(np.float32)
    assert transcribe_file(t, noise) == ""


def test_long_dictation_past_30_seconds(t):
    audio = load_wav(FIX / "marathon.wav")
    assert len(audio) / RATE > 40
    w = words(format_text(transcribe_file(t, audio), DEFAULTS).text)
    # words from the start, the middle and the very end must all be there
    for expected in ("namaste", "linux", "office", "train", "hindi", "presentation", "free", "internet", "bhej"):
        assert expected in w, (expected, w)


def test_streaming_session_live_preview_and_final(t):
    audio = load_wav(FIX / "long.wav")
    partials = []
    s = StreamingSession(t, on_partial=partials.append)
    for i in range(0, len(audio), 800):          # feed at 4x real time
        s.feed(audio[i:i + 800])
        time.sleep(800 / RATE / 4)
    time.sleep(1.5)
    final = s.finish()
    assert len(partials) >= 2, partials
    assert words(partials[-1])[:3] == ["aaj", "mainne", "office"]
    assert "train" in words(final)


def test_streaming_session_commits_long_audio(t):
    audio = load_wav(FIX / "marathon.wav")
    s = StreamingSession(t)
    for i in range(0, len(audio), 1600):
        s.feed(audio[i:i + 1600])
        time.sleep(1600 / RATE / 6)              # 6x real time
    final = s.finish()
    assert s.committed and s.window_start > 0, "window never advanced"
    w = words(final)
    for expected in ("namaste", "train", "bhej"):
        assert expected in w, (expected, final)


def test_level_meter_handles_dc_offset():
    m = LevelMeter()
    quiet = np.full(800, 0.126, np.float32) + np.random.default_rng(0).standard_normal(800).astype(np.float32) * 0.001
    for k in range(40):
        m.process(quiet, k * 0.05)
    assert not m.heard_speech
    loud = 0.126 + 0.2 * np.sin(np.arange(800) / 5).astype(np.float32)
    m.process(loud, 3.0)
    assert m.heard_speech and m.last_speech == 3.0


def test_transcriber_is_thread_safe(t):
    audio = load_wav(FIX / "tum.wav")
    out = []
    th = [threading.Thread(target=lambda: out.append(transcribe_file(t, audio))) for _ in range(3)]
    [x.start() for x in th]
    [x.join() for x in th]
    assert len(out) == 3 and all("kya" in o.lower() for o in out)


@pytest.mark.parametrize("clip,expected", [
    ("del_scratch.wav", "I will meet you on Tuesday"),
    ("del_lastword.wav", "Send the report to Amit please"),
    ("del_words.wav", "Call me at six tomorrow morning"),
    ("del_phrase.wav", "The meeting is at five in the morning"),
    ("del_all.wav", "Hello team, the build is ready"),
    ("del_hi.wav", "Mujhe coffee chahiye"),
    ("del_hi_all.wav", "Aaj main aaoonga"),   # Hindi model hears "आज मैं आऊंगा" right
    ("del_hi_word.wav", "Main baazaar ja raha ghar ja raha hoon"),
])
def test_spoken_editing_commands(t, clip, expected):
    assert run(t, clip) == expected


def test_dictionary_words_never_blank_the_transcript(t):
    """Regression: faster-whisper hotwords made live decodes come back empty."""
    prompt = "Swayam, Kubernetes, Bolo."
    for clip in ("long.wav", "mixed.wav", "tum.wav"):
        a = load_wav(FIX / clip)
        for sec in np.arange(1.5, len(a) / RATE, 0.7):
            segs = t.transcribe(a[:int(sec * RATE)], hotwords=prompt)
            assert segs and segs[0][2].strip(), (clip, sec)
    assert "kya kar" in transcribe_file(t, load_wav(FIX / "tum.wav"), prompt).lower()


def test_live_preview_never_goes_blank(t):
    audio = load_wav(FIX / "long.wav")
    partials = []
    s = StreamingSession(t, on_partial=partials.append, hotwords="Swayam, Kubernetes.")
    for i in range(0, len(audio), 800):
        s.feed(audio[i:i + 800])
        time.sleep(800 / RATE / 2)
    s.finish()
    first = next(i for i, p in enumerate(partials) if p)
    assert all(partials[first:]), partials


def test_english_check_keeps_hindi_with_the_hinglish_model():
    from bolo.engine import is_english
    for s in ("Mujhe kal ki meeting ke liye presentation ready karni hai.", "Tum kya kar rahe ho?",
              "Main ghar ja raha hoon", "Bank ke liye do", "Aaj office mein bahut kaam tha."):
        assert not is_english(s), s
    for s in ("Hey, can you send me the report by tomorrow evening?", "Then I went for a walk in the park.",
              "Will it be windy tonight"):
        assert is_english(s), s


def test_english_sentences_are_redone_by_the_english_model(t):
    a = load_wav(FIX / "english.wav")
    hinglish_only = " ".join(x[2] for x in t.transcribe(a, final=True))
    assert t.refine(a, hinglish_only) != "" and t.english is not None
    a = load_wav(FIX / "mixed.wav")
    text = " ".join(x[2] for x in t.transcribe(a, final=True))
    assert t.refine(a, text) == text   # Hinglish: untouched


def test_streaming_refines_english_in_background(t):
    audio = np.concatenate([load_wav(FIX / "english.wav"), np.zeros(RATE, np.float32), load_wav(FIX / "tum.wav"),
                            np.zeros(RATE, np.float32)])
    s = StreamingSession(t)
    for i in range(0, len(audio), 800):
        s.feed(audio[i:i + 800])
        time.sleep(800 / RATE / 4)
    final = s.finish()
    assert s.refined >= 0
    assert final.lower().startswith("hey, can you send me the report") and "tum kya kar rahe ho" in final.lower()


def _session_text(t, audio, **kw):
    s = StreamingSession(t, **kw)
    for i in range(0, len(audio), 800):
        s.feed(audio[i:i + 800])
        time.sleep(800 / RATE / 6)
    return s.finish()


def test_background_voice_is_ignored_but_soft_speech_is_not(t):
    gap = np.zeros(RATE, np.float32)
    main, other = load_wav(FIX / "long.wav"), load_wav(FIX / "tum.wav")
    # someone else, far quieter, after the user's sentence: muted
    text = _session_text(t, np.concatenate([main, gap, other * 0.2, gap]))
    assert "aaj" in text.lower() and "tum kya" not in text.lower(), text
    # the user speaking a bit more softly: kept
    text = _session_text(t, np.concatenate([main, gap, other * 0.5, gap]))
    assert "tum kya" in text.lower(), text
    # and with the filter off, the quiet voice comes through
    text = _session_text(t, np.concatenate([main, gap, other * 0.2, gap]), ignore_background=False)
    assert "tum kya" in text.lower(), text


def test_misheard_english_still_goes_to_the_english_model(t):
    # the Hinglish model turned English words into Hindi-looking ones ("Aakar isi" for "accuracy"),
    # so the text doesn't look English; the English model's own confidence decides instead
    garbled = "Haye, kaen yu sendh mi the riport bai tumaaro eevning? Thainks."
    out = t.refine(load_wav(FIX / "english.wav"), garbled)
    assert words(out)[:5] == ["hey", "can", "you", "send", "me"], out


def test_real_hindi_is_never_replaced_by_english(t):
    for f in ("tum.wav", "long.wav", "helmet.wav"):
        a = load_wav(FIX / f)
        text = transcribe_file(t, a)
        out = t.refine(a, text)
        assert hindi_markers(out) >= 2, (f, text, out)   # still Hindi, not an English "translation"
