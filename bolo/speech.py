"""Read aloud: speaks text (usually an AI chat answer, in Markdown) in an Indian accent.

prepare() turns Markdown into plain sentences (code blocks, tables, links and symbols are made
speakable). A Narration synthesises those sentences in the background, in order, into one
growing 24 kHz 16-bit buffer that the player streams from, so playback starts after the
first sentence instead of after the whole text.

Voices:
  online  Microsoft's free Read Aloud voices (the ones Edge uses), Indian English:
          en-IN-NeerjaNeural / en-IN-PrabhatNeural, with Hindi voices for Devanagari.
          No key. The text is sent to Microsoft.
  offline Kokoro-82M (Apache-2.0) with its Hindi voices reading English: an Indian accent,
          nothing leaves the computer. ~1.7x faster than real time on a laptop CPU.
"""
import asyncio
import io
import re
import threading
import time
import unicodedata
from dataclasses import dataclass

import numpy as np

SR = 24000

# id: (engine, voice, label)
# id: (engine, voice, label[, {"rate", "pitch", "hindi_pitch"}]). rate/pitch shape the voice (lower, slower =
# softer and huskier); the player's speed control comes on top of that.
VOICES = {
    "janeman": ("edge", "hi-IN-SwaraNeural", "Janeman: soft, low, Indian (Swara), Hindi native (online)",
                {"rate": "-10%", "pitch": "-12Hz", "hindi_pitch": "-6Hz"}),
    "professional": ("edge", "hi-IN-SwaraNeural", "Professional: calm and clear, Indian (Swara), Hindi native (online)",
                     {"rate": "-4%", "pitch": "-4Hz", "hindi_pitch": "-2Hz"}),
    "neerja": ("edge", "en-IN-NeerjaNeural", "Neerja: Indian English, female (online)"),
    "neerja-expressive": ("edge", "en-IN-NeerjaExpressiveNeural", "Neerja Expressive: livelier, female (online)"),
    "swara": ("edge", "hi-IN-SwaraNeural", "Swara: soft Hindi-English voice, female (online)"),
    "aarohi": ("edge", "mr-IN-AarohiNeural", "Aarohi: Marathi-English voice, female (online)"),
    "shruti": ("edge", "te-IN-ShrutiNeural", "Shruti: Telugu-English voice, female (online)"),
    "prabhat": ("edge", "en-IN-PrabhatNeural", "Prabhat: Indian English, male (online)"),
    "madhur": ("edge", "hi-IN-MadhurNeural", "Madhur: Hindi-English voice, male (online)"),
    "offline-f": ("kokoro", "hf_alpha", "Offline, female (Kokoro, stays on this computer)"),
    "offline-f2": ("kokoro", "hf_beta", "Offline, female 2 (Kokoro, stays on this computer)"),
    "offline-m": ("kokoro", "hm_omega", "Offline, male (Kokoro, stays on this computer)"),
}
# Devanagari sentences go to a Hindi voice of the same gender
HINDI_VOICE = {"en-IN-NeerjaNeural": "hi-IN-SwaraNeural", "en-IN-NeerjaExpressiveNeural": "hi-IN-SwaraNeural",
               "mr-IN-AarohiNeural": "hi-IN-SwaraNeural", "te-IN-ShrutiNeural": "hi-IN-SwaraNeural",
               "en-IN-PrabhatNeural": "hi-IN-MadhurNeural"}
OFFLINE_FOR = {"janeman": "offline-f2", "professional": "offline-f2", "neerja": "offline-f", "neerja-expressive": "offline-f", "swara": "offline-f2", "aarohi": "offline-f",
               "shruti": "offline-f", "prabhat": "offline-m", "madhur": "offline-m"}
SPEEDS = [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5]

GAP_SENTENCE = 0.18    # seconds of silence between sentences
GAP_BLOCK = 0.45       # after a heading, list item or paragraph


# ---------------------------------------------------------------- text → sentences

@dataclass
class Sentence:
    start: int        # character span in the display text
    end: int
    gap: float        # silence after it, seconds

    def text(self, display):
        return display[self.start:self.end]


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>()\]]+", re.I)
_ABBREV = re.compile(r"(?:\b(?:e\.g|i\.e|etc|vs|Mr|Mrs|Ms|Dr|St|Jr|Sr|approx|No|Fig|Rs|Inc|Ltd|Co)\.|\b[A-Z]\.)$")


def _inline(s):
    """Markdown/HTML inline markup → plain text that still reads well."""
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)                 # images → alt text
    s = re.sub(r"\[([^\]]+)\]\((?:[^()]|\([^)]*\))*\)", r"\1", s)    # [text](url) → text
    s = re.sub(r"<(https?://[^>]+)>", r"\1", s)
    s = re.sub(r"</?[a-zA-Z][^>]*>", "", s)                          # HTML tags
    s = re.sub(r"`([^`]*)`", r"\1", s)                               # inline code
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)                        # bold
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s)   # *italic*
    s = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"\1", s)     # _italic_ (not snake_case)
    s = re.sub(r"~~(.+?)~~", r"\1", s)
    s = re.sub(r"\[\^?\d+\]", "", s)                                  # footnote marks [1]
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    # pictographs and decorations (emoji, check marks, box drawing) are not read
    s = "".join(c for c in s if not (unicodedata.category(c) == "So" and c not in "₹°©®™")
                and not (0xFE00 <= ord(c) <= 0xFE0F) and ord(c) != 0x200D)
    s = re.sub(r"[\u2500-\u257F\u2580-\u259F]", "", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _blocks(text):
    """Yields (kind, text) per spoken block: 'p' paragraph text, 'li' list item/heading/row."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    para, i = [], 0

    def flush():
        if para:
            yield "p", " ".join(para)
            para.clear()
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        fence = re.match(r"^(`{3,}|~{3,})\s*([\w+#.-]*)", line)
        if fence:
            yield from flush()
            mark, lang, n = fence.group(1), fence.group(2), 0
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(mark[:3]):
                n += 1 if lines[i].strip() else 0
                i += 1
            i += 1
            what = f"{lang} code" if lang and lang.lower() not in ("text", "txt", "plain") else "code"
            yield "li", f"[{what}, {n} line{'s' if n != 1 else ''}, skipped]"
            continue
        i += 1
        if not line:
            yield from flush()
            continue
        if re.fullmatch(r"[-*_=]{3,}", line.replace(" ", "")):            # horizontal rule
            yield from flush()
            continue
        if line.startswith("|") or (line.count("|") >= 2 and "|" in line[1:-1]):
            if re.fullmatch(r"\|?[\s:|-]+\|?", line):                      # |---|---|
                continue
            yield from flush()
            cells = [_inline(c) for c in line.strip("|").split("|")]
            cells = [c for c in cells if c]
            if cells:
                yield "li", ", ".join(cells)
            continue
        m = re.match(r"^(#{1,6}\s+|>+\s?|[-*+•]\s+(?:\[[ xX]\]\s+)?|\d{1,3}[.)]\s+)", line)
        if m:
            yield from flush()
            body = line[m.end():]
            mark = m.group(1).strip()
            if re.match(r"\d", mark):
                body = f"{mark[:-1]}. {body}"
            if mark.startswith(">"):
                para.append(_inline(body))
            elif _inline(body):
                yield "li", _inline(body)
            continue
        para.append(_inline(line))
    yield from flush()


def _split_sentences(s):
    """Sentence spans inside one block (start, end offsets into s)."""
    out, start = [], 0
    for m in re.finditer(r"[.!?।]+[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9\u0900-\u097F])", s):
        before = s[start:m.start() + 1]
        if _ABBREV.search(before.strip()):
            continue
        out.append((start, m.start() + len(m.group(0).rstrip())))
        start = m.end()
    if s[start:].strip():
        out.append((start, len(s.rstrip())))
    # very short pieces ("Ok.", "Yes!") are merged into the next so voices keep their flow
    merged = []
    for a, b in out:
        if merged and merged[-1][1] - merged[-1][0] < 25 and \
                is_hindi(s[merged[-1][0]:merged[-1][1]]) == is_hindi(s[a:b]):
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    # very long sentences are cut at commas/semicolons so the first audio arrives quickly
    final = []
    for a, b in merged:
        while b - a > 320:
            cut = max(s.rfind(p, a, a + 300) for p in (", ", "; ", ": ", " - ", " – "))
            if cut <= a + 60:
                cut = s.rfind(" ", a, a + 300)
                if cut <= a:
                    break
            final.append((a, cut + 1))
            a = cut + 1
            while a < b and s[a] == " ":
                a += 1
        final.append((a, b))
    return final


def prepare(text):
    """Markdown → (display text, [Sentence]). The display text is what the player shows and
    highlights; each Sentence is one piece of synthesis."""
    display, sents, prev = "", [], None
    for kind, block in _blocks(text or ""):
        block = block.strip()
        if not block:
            continue
        if kind == "li" and not re.search(r"[.!?।:;,\]]$", block):
            block += "."            # a list item or heading ends with a pause
        if display:
            display += "\n\n" if "p" in (kind, prev) else "\n"
        prev = kind
        base = len(display)
        spans = _split_sentences(block)
        for j, (a, b) in enumerate(spans):
            last = j == len(spans) - 1
            sents.append(Sentence(base + a, base + b, GAP_BLOCK if last else GAP_SENTENCE))
        display += block
    return display, sents


_SAY = [
    (re.compile(r"\s*(?:→|->|=>|⟶)\s*"), " to "),
    (re.compile(r"\s*(?:←|<-)\s*"), " from "),
    (re.compile(r"(?<=\d)\s*[x×]\s*(?=\d)"), " by "),
    (re.compile(r"(?<=\d)\s*-\s*(?=\d)"), " to "),
    (re.compile(r"\s+&\s+"), " and "),
    (re.compile(r"(?<!\w)/(?!\w)"), " or "),
    (re.compile(r"\s*\|\s*"), ", "),
    (re.compile(r"\.\.\.|…"), ", "),
    (re.compile(r"[*_#`~^<>{}\[\]\\]+"), " "),
]


def speakable(sentence):
    """What the voice is actually given: URLs become their site name, symbols become words."""
    def site(m):
        host = re.sub(r"^(?:https?://)?(?:www\.)?", "", m.group(0), flags=re.I).split("/")[0]
        return f"link to {host}" if host else "a link"
    s = _URL.sub(site, sentence)
    if s.startswith("[") and s.endswith("skipped].") or s.startswith("[") and s.endswith("skipped]"):
        return s.strip("[].").replace(", skipped", ". Skipped") + "."
    for rx, rep in _SAY:
        s = rx.sub(rep, s)
    return re.sub(r"\s+", " ", s).strip(" ,")


def is_hindi(sentence):
    letters = [c for c in sentence if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if _DEVANAGARI.match(c)) > len(letters) * 0.4


# ---------------------------------------------------------------- voices

def _trim(pcm, keep=0.05, thr=0.008):
    """Drops silence at both ends (voices pad differently), keeping `keep` seconds."""
    loud = np.flatnonzero(np.abs(pcm) > thr)
    if not len(loud):
        return pcm[:0]
    k = int(keep * SR)
    return pcm[max(0, loud[0] - k):loud[-1] + k]


def decode_mp3(data):
    import av
    c = av.open(io.BytesIO(data))
    rs = av.AudioResampler(format="flt", layout="mono", rate=SR)
    out = []
    for f in c.decode(audio=0):
        for g in rs.resample(f):
            out.append(g.to_ndarray().reshape(-1))
    for g in rs.resample(None):
        out.append(g.to_ndarray().reshape(-1))
    c.close()
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


class EdgeVoice:
    """Microsoft's free online neural voices (no key). Raises on network failure."""
    engine = "edge"
    workers = 3     # parallel requests keep synthesis well ahead of 2.5x playback

    def __init__(self, voice, opts=None):
        self.voice = voice
        self.opts = opts or {}

    def synth(self, text):
        import edge_tts
        hindi = is_hindi(text)
        voice = HINDI_VOICE.get(self.voice, self.voice) if hindi else self.voice
        rate = self.opts.get("rate", "+0%")
        # Hindi keeps a lighter change so it still sounds like a native speaker
        pitch = self.opts.get("hindi_pitch" if hindi else "pitch", self.opts.get("pitch", "+0Hz"))

        async def run():
            buf = bytearray()
            comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, connect_timeout=8, receive_timeout=30)
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    buf.extend(chunk["data"])
            return bytes(buf)
        last = None
        for attempt in range(3):
            try:
                data = asyncio.run(run())
                if data:
                    return decode_mp3(data)
                last = RuntimeError("the voice service sent no audio")
            except Exception as e:      # network, DNS, throttling: retry with a short back-off
                last = e
            time.sleep(0.8 * (attempt + 1))
        raise RuntimeError(f"online voice failed: {last}")


class KokoroVoice:
    """Kokoro-82M on the CPU. One shared model (≈400 MB RAM while loaded)."""
    engine = "kokoro"
    workers = 1     # onnxruntime already uses all cores
    _model, _lock = None, threading.Lock()

    def __init__(self, voice):
        self.voice = voice

    @staticmethod
    def available():
        from . import models
        try:
            import kokoro_onnx  # noqa: F401
        except ImportError:
            return False
        return models.installed("kokoro")

    @classmethod
    def model(cls):
        with cls._lock:
            if cls._model is None:
                from kokoro_onnx import Kokoro
                from .config import MODELS_DIR
                d = MODELS_DIR / "kokoro"
                cls._model = Kokoro(str(d / "kokoro-v1.0.int8.onnx"), str(d / "voices-v1.0.bin"))
            return cls._model

    @classmethod
    def unload(cls):
        with cls._lock:
            cls._model = None

    def synth(self, text):
        k = self.model()
        with self._lock:     # one synthesis at a time: the model is not re-entrant-safe
            pcm, sr = k.create(text, voice=self.voice, speed=1.0, lang="hi" if is_hindi(text) else "en-us")
        pcm = np.asarray(pcm, np.float32)
        if sr != SR:
            idx = np.linspace(0, len(pcm) - 1, int(len(pcm) * SR / sr))
            pcm = np.interp(idx, np.arange(len(pcm)), pcm).astype(np.float32)
        return pcm


def make_voice(voice_id):
    engine, name, _label, *opts = VOICES.get(voice_id, VOICES["janeman"])
    return EdgeVoice(name, opts[0] if opts else None) if engine == "edge" else KokoroVoice(name)


class FakeVoice:
    """For tests (BOLO_TTS_FAKE=1): a tone per sentence, ~60 ms per character, no network."""
    engine = "fake"
    workers = 2

    def __init__(self, voice=None, delay=0.0):
        self.delay = delay

    def synth(self, text):
        time.sleep(self.delay)
        n = int(max(0.3, len(text) * 0.06) * SR)
        t = np.arange(n) / SR
        return (0.3 * np.sin(2 * np.pi * (180 + len(text) % 200) * t)).astype(np.float32)


# ---------------------------------------------------------------- narration

class Narration:
    """Synthesises every sentence in order into one growing int16 buffer.

    `starts[i]` is the sample where sentence i begins (filled as sentences arrive),
    `samples` how much audio is ready, `done` when all of it is."""

    def __init__(self, text, voice, on_progress=None, fallback=None):
        self.display, self.sents = prepare(text)
        self.voice, self.fallback = voice, fallback
        self.on_progress = on_progress or (lambda: None)
        self.buf = bytearray()
        self.starts = []
        self.lock = threading.Lock()
        self.cancelled = False
        self.done = not self.sents
        self.error = None
        self.notice = None          # e.g. "No internet: using the offline voice"
        self._results = {}
        self._next = 0
        self._cv = threading.Condition()
        self.chars_done = 0
        if self.sents:
            for _ in range(max(1, voice.workers)):
                threading.Thread(target=self._work, daemon=True).start()

    @property
    def samples(self):
        return len(self.buf) // 2

    def seconds_ready(self):
        return self.samples / SR

    def estimate_total(self):
        """Total length in seconds: exact when done, else extrapolated from what is ready."""
        if self.done or not self.sents:
            return self.seconds_ready()
        total_chars = sum(s.end - s.start for s in self.sents)
        if self.chars_done:
            return self.seconds_ready() * total_chars / self.chars_done
        return total_chars / 15.0      # ~15 characters a second at normal speed

    def read(self, start, n):
        """int16 bytes for samples [start, start+n) that are ready (may be shorter)."""
        with self.lock:
            return bytes(self.buf[start * 2:(start + n) * 2])

    def sentence_at(self, sample):
        import bisect
        with self.lock:
            return max(0, bisect.bisect_right(self.starts, sample) - 1) if self.starts else 0

    def cancel(self):
        self.cancelled = True
        with self._cv:
            self._cv.notify_all()

    def _take(self):
        with self._cv:
            if self._next >= len(self.sents) or self.cancelled:
                return None
            i, self._next = self._next, self._next + 1
            return i

    def _synth(self, i):
        text = speakable(self.sents[i].text(self.display))
        if not re.search(r"\w", text):
            return np.zeros(int(0.1 * SR), np.float32)
        try:
            return self.voice.synth(text)
        except Exception:
            if self.fallback is None:
                raise
            if self.voice.engine != self.fallback.engine:
                self.notice = "Online voice unreachable: using the offline voice"
                self.voice = self.fallback
            return self.fallback.synth(text)

    def _work(self):
        while True:
            i = self._take()
            if i is None:
                return
            try:
                pcm = self._synth(i)
            except Exception as e:
                self.error = str(e)
                self.cancelled = True
                self.done = True
                self.on_progress()
                return
            if self.cancelled:
                return
            pcm = _trim(pcm)
            gap = np.zeros(int(self.sents[i].gap * SR), np.float32)
            pcm16 = (np.clip(np.concatenate([pcm, gap]), -1, 1) * 32767).astype("<i2").tobytes()
            with self._cv:
                self._results[i] = pcm16
                # append every finished sentence that is next in order
                while len(self.starts) in self._results:
                    j = len(self.starts)
                    data = self._results.pop(j)
                    with self.lock:
                        self.starts.append(len(self.buf) // 2)
                        self.buf.extend(data)
                    s = self.sents[j]
                    self.chars_done += s.end - s.start
                if len(self.starts) == len(self.sents):
                    self.done = True
            self.on_progress()
