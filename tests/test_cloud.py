"""The online engine (Groq) against a fake Groq server: what is sent, what comes back,
and that every failure falls back to the offline text."""
import io
import time
import wave
from pathlib import Path

import numpy as np
import pytest

from bolo import cloud as C
from bolo.audio import RATE, load_wav
from bolo.engine import StreamingSession, Transcriber
from fake_groq import FakeGroq

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture()
def fake(monkeypatch):
    f = FakeGroq()
    monkeypatch.setattr(C, "API", f.url)
    yield f
    f.close()


@pytest.fixture(scope="module")
def t():
    return Transcriber("swift", 8, english="small.en", hindi="small-hindi")


def stream(t, cloud, name, words=None):
    audio = load_wav(FIX / name)
    s = StreamingSession(t, cloud=cloud, words=words)
    for i in range(0, len(audio), 1600):
        s.feed(audio[i:i + 1600])
        time.sleep(1600 / RATE / 6)
    return s, s.finish()


def test_wav_is_16k_mono_pcm():
    with wave.open(io.BytesIO(C.wav_bytes(np.zeros(RATE, np.float32)))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == (RATE, 1, 2, RATE)


def test_plausible_rejects_answers_and_devanagari():
    src = "तुम क्या कर रहे हो"
    assert C.plausible(src, "Tum kya kar rahe ho?")
    assert not C.plausible(src, "तुम क्या कर रहे हो")
    assert not C.plausible(src, "Sure! Here is the text you asked for, written in Hinglish with punctuation: tum kya kar rahe ho")
    assert not C.plausible(src, "Tum")


def test_key_file_is_private(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(C, "KEY_FILE", tmp_path / "groq.key")
    monkeypatch.delenv("BOLO_GROQ_KEY", raising=False)
    C.save_key(" gsk_test ")
    assert C.load_key() == "gsk_test"
    assert (tmp_path / "groq.key").stat().st_mode & 0o077 == 0
    C.save_key("")
    assert C.load_key() is None


def test_hindi_goes_to_whisper_then_llm(t, fake):
    c = C.Cloud("gsk_x")
    s, final = stream(t, c, "tum.wav", words=["Bolo"])
    assert final == "Tum kya kar rahe ho?"
    assert fake.paths() == ["transcriptions", "completions"]
    asr = fake.requests[0][1]
    assert asr["model"] == "whisper-large-v3" and asr["language"] == "hi" and asr["auth"] == "Bearer gsk_x"
    assert "Bolo" in asr["prompt"]
    llm = fake.requests[1][1]["messages"][1]["content"]
    assert "तुम क्या कर रहे हो" in llm and "Bolo" in llm   # Whisper text + dictionary go to the LLM
    assert s.cloud_used == 1 and s.cloud_failed == 0


def test_english_skips_the_llm(t, fake):
    fake.asr_text = "Hello everyone, the build is ready for testing."
    s, final = stream(t, C.Cloud("k"), "english.wav")
    assert fake.paths() == ["transcriptions"]
    assert fake.requests[0][1]["language"] == "en"
    assert final == "Hello everyone, the build is ready for testing."


def test_bad_llm_reply_is_romanised_locally(t, fake):
    fake.llm_text = "Sure! Here is your text in Hinglish, nicely formatted for chat: tum kya kar rahe ho"
    _, final = stream(t, C.Cloud("k"), "tum.wav")
    assert final.lower().split()[:5] == ["tum", "kya", "kar", "rahe", "ho"]


@pytest.mark.parametrize("status", [429, 401, 500])
def test_failures_keep_the_offline_text(t, fake, status):
    fake.status = status
    c = C.Cloud("k")
    s, final = stream(t, c, "tum.wav")
    assert final.lower().strip(" .?").split() == ["tum", "kya", "kar", "rahe", "ho"]
    assert s.cloud_failed == 1
    if status in (429, 401):
        assert not c.available       # stops asking until the limit resets
        s2 = StreamingSession(t, cloud=c)
        assert s2.cloud is None
        s2.cancel()


def test_no_internet_keeps_the_offline_text(t, monkeypatch):
    monkeypatch.setattr(C, "API", "http://127.0.0.1:9/openai/v1")   # nothing listens there
    s, final = stream(t, C.Cloud("k"), "tum.wav")
    assert final.lower().strip(" .?").split() == ["tum", "kya", "kar", "rahe", "ho"]
    assert s.cloud_failed == 1


def test_silence_never_reaches_the_cloud(t, fake):
    s = StreamingSession(t, cloud=C.Cloud("k"))
    rng = np.random.default_rng(0)
    for _ in range(40):
        s.feed((rng.normal(0, 0.002, 1600)).astype(np.float32))
        time.sleep(0.02)
    assert s.finish() == ""
    assert fake.requests == []


def test_long_dictation_is_sent_in_groups(t, fake):
    fake.llm_text = "Ek do teen."
    s, _ = stream(t, C.Cloud("k"), "marathon.wav")
    n = fake.paths().count("transcriptions")
    # 47 s of speech in >= 12 s groups: a few requests, not one per sentence
    assert 2 <= n <= 4, fake.paths()


def test_typographic_punctuation_becomes_plain(t, fake):
    fake.llm_text = "Jise kabhi\u2011kabhi \u201cscheme\u201d kaha jaata hai\u2014sach mein."
    _, final = stream(t, C.Cloud("k"), "tum.wav")
    assert final == 'Jise kabhi-kabhi "scheme" kaha jaata hai - sach mein.'


def test_model_download_retries_a_network_hiccup(tmp_path, monkeypatch):
    """One failed connection (DNS, Wi-Fi) must not abort the first-run download."""
    import hashlib
    import urllib.error
    from bolo import models
    data = b"model bytes"
    spec = {"repo": "r/m", "rev": "x", "about": "test", "mb": 1, "bytes": len(data),
            "files": {"model.bin": hashlib.sha256(data).hexdigest()}}
    monkeypatch.setitem(models.CATALOG, "fake", spec)
    monkeypatch.setattr(models.time, "sleep", lambda s: None)
    calls = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise urllib.error.URLError("Temporary failure in name resolution")
        return Resp(data)
    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    dest = models.download("fake", models_dir=tmp_path)
    assert (dest / "model.bin").read_bytes() == data and len(calls) == 2
