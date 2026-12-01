"""Speech to text with a Hinglish Whisper model, plus live streaming on top of it."""
import queue
import re
import threading
import time

import numpy as np

from .audio import RATE
from .config import MODELS_DIR

# Phrases Whisper invents on silence or noise (dropped when unsure).
HALLUCINATIONS = re.compile(
    r"(?i)^\s*(thank you\.?|thanks for watching[.!]?|please subscribe.*|subtitles by.*|you\.?|bye\.?|\.+|"
    r"dhanyavaad\.?|dhanyawad\.?|shukriya\.?)\s*$")
# A lone noise word for a whole stretch of audio is a breath, click or chime, not speech
# (the "huh" at the start). Always dropped.
NOISE_ONLY = re.compile(r"(?i)^\W*(huh|hmm+|hm+|uh+|um+|ah+|oh+|mm+|mhm+|ha+|eh+)\W*$")
# Bracketed sound descriptions: "[Music]", "(laughs)", "(inaudible)" (as VoiceInk strips them)
BRACKETED = re.compile(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}|<[^>]*>")


class Transcriber:
    """The Hinglish model, plus an optional English model that re-does sentences
    which are clearly English (much better on Indian-accented English)."""

    def __init__(self, model="swift", threads=4, english=None, hindi=None):
        from faster_whisper import WhisperModel
        path = MODELS_DIR / model
        if not (path / "model.bin").exists():
            raise FileNotFoundError(f"model not found at {path}; run install.sh")
        self.model = WhisperModel(str(path), device="cpu", compute_type="int8", cpu_threads=threads)
        self.lock = threading.Lock()
        self.threads = threads
        self.english = None
        self.hindi = None
        self.hindi_lock = threading.Lock()
        if english:
            self.set_english(english)
        if hindi:
            self.set_hindi(hindi)

    def set_hindi(self, name):
        """Loads (or drops) the Hindi model used to re-do pure-Hindi sentences."""
        from faster_whisper import WhisperModel
        path = MODELS_DIR / (name or "")
        if not name or not (path / "model.bin").exists():
            self.hindi = None
            return
        # half the threads: it re-checks in the background and must not slow the live text
        self.hindi = WhisperModel(str(path), device="cpu", compute_type="int8",
                                  cpu_threads=max(2, self.threads // 2))

    def set_english(self, name):
        """Loads (or with a falsy name, drops) the English model. Missing model = off."""
        if not name:
            self.english = None
            return
        try:
            self.english = Transcriber(name, self.threads)
        except FileNotFoundError:
            self.english = None

    # The English model's average log-probability above which it is trusted even when the
    # Hinglish model's text doesn't look English: an Indian-accented English word misheard as
    # Hindi ("Aakar isi" for "accuracy") otherwise keeps the whole sentence from the English
    # model. Real Indian English (Svarah) 10.5% → 9.4% wrong words; Hindi and Hinglish unchanged
    # (tests/long/router_eval.py).
    ENGLISH_CONFIDENT = -0.4

    def refine(self, audio, text, hotwords=None):
        """Re-does a finished sentence with a stronger model when it is clearly
        English (English model) or pure Hindi (Hindi model). Otherwise unchanged."""
        if self.english is not None and is_english(text):
            better = join(s[2] for s in self.english.transcribe(audio, final=True, hotwords=hotwords))
            return better or text
        if self.english is not None and hindi_markers(text) <= 1 and len(text.split()) >= 2:
            en, logprob = self.english.confidence(audio, hotwords)
            if logprob > self.ENGLISH_CONFIDENT and is_english(en):
                return en
        if self.hindi is not None and is_pure_hindi(text):
            return self._refine_hindi(audio, text)
        return text

    def _refine_hindi(self, audio, text):
        from .romanize import has_devanagari, romanize
        with self.hindi_lock:
            segs, _ = self.hindi.transcribe(audio, language="hi", beam_size=4, vad_filter=True,
                                            condition_on_previous_text=False,
                                            vad_parameters={"min_silence_duration_ms": 1000, "speech_pad_ms": 300})
            dev = " ".join(BRACKETED.sub(" ", s.text).strip() for s in segs
                           if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8))
        better = collapse_loops(" ".join(romanize(dev).replace(".", " ").split()))
        n_old, n_new = len(text.split()), len(better.split())
        # safety: keep the Hinglish model's version if the re-do looks off
        # more than one extra word = the Hindi model invented something; keep the original
        if not better or has_devanagari(better) or not (0.6 * n_old <= n_new <= n_old + 1):
            return text
        better = merge_english(text, better)
        end = re.search(r"[.?!]+$", text.strip())
        return better + (end.group(0) if end else "")

    def confidence(self, audio, hotwords=None):
        """(text, average token log-probability) of a full-quality decode."""
        with self.lock:
            segs, _ = self.model.transcribe(audio, language="en", beam_size=4, condition_on_previous_text=False,
                                            vad_filter=True, initial_prompt=hotwords or None,
                                            vad_parameters={"min_silence_duration_ms": 1000, "speech_pad_ms": 300})
            segs = [s for s in segs if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)]
        n = sum(len(s.tokens) for s in segs)
        if not n:
            return "", -9.0
        text = collapse_loops(join(BRACKETED.sub(" ", s.text) for s in segs))
        if NOISE_ONLY.match(text) or HALLUCINATIONS.match(text):
            return "", -9.0
        return text, sum(s.avg_logprob * len(s.tokens) for s in segs) / n

    def transcribe(self, audio, final=False, hotwords=None):
        """Returns a list of (start_s, end_s, text). Romanised Hinglish or English."""
        if len(audio) < RATE * 0.3:
            return []
        with self.lock:
            segments, _ = self.model.transcribe(
                audio,
                # The Hinglish fine-tune emits romanised text under the English language token.
                language="en",
                beam_size=4 if final else 1,
                temperature=[0.0, 0.2, 0.4] if final else 0.0,
                condition_on_previous_text=False,
                vad_filter=final,
                vad_parameters={"min_silence_duration_ms": 1000, "speech_pad_ms": 300},
                # Dictionary words go in as a prompt. faster-whisper's `hotwords`
                # made this model return nothing for some windows.
                initial_prompt=hotwords or None,
                no_speech_threshold=0.6,
                # a half-finished sentence can send the live decode into a loop ("i i i i i");
                # cap it well above real speech (Hinglish peaks near 8 tokens/s). Final passes
                # are uncapped: Whisper's compression-ratio fallback catches loops there.
                max_new_tokens=None if final else min(440, int(len(audio) / RATE * 15) + 30),
            )
            out = []
            prompt_words = set(re.findall(r"\w+", (hotwords or "").lower()))
            for s in segments:
                text = BRACKETED.sub(" ", s.text).strip()
                if not text or (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8):
                    continue
                if NOISE_ONLY.match(text):
                    continue
                if HALLUCINATIONS.match(text) and s.avg_logprob < -0.4:
                    continue
                said = set(re.findall(r"\w+", text.lower()))
                if prompt_words and said and said <= prompt_words:
                    continue  # the model echoed the dictionary hint, nobody said it
                out.append((s.start, s.end, collapse_loops(text)))
            return out


MIN_CHUNK, MAX_CHUNK = 8, 25  # seconds


def collapse_loops(text, max_n=6):
    """Cuts Whisper repetition loops: any 1-6 word phrase repeated 3+ times in a row
    is kept once (twice for single words, so Hindi doubling like "halki halki" stays)."""
    toks = text.split()
    norm = [re.sub(r"\W", "", t.lower()) for t in toks]
    out, i = [], 0
    while i < len(toks):
        for n in range(1, max_n + 1):
            reps = 1
            while i + (reps + 1) * n <= len(toks) and norm[i + reps * n:i + (reps + 1) * n] == norm[i:i + n]:
                reps += 1
            if reps >= 3:
                keep = 2 if n == 1 else 1
                out += toks[i:i + keep * n]
                i += reps * n
                break
        else:
            out.append(toks[i])
            i += 1
    return " ".join(out)


_VOCAB = {}


def _vocab():
    """English words (SCOWL word list shipped in assets/, so every system gets the same
    answers) and the Hindi markers that are not also English."""
    if not _VOCAB:
        import gzip
        from pathlib import Path
        from .formatter import ENGLISH_HINTS, HINDI_HINTS
        words = set(ENGLISH_HINTS)
        with gzip.open(Path(__file__).parent / "assets" / "english-words.txt.gz", "rt", encoding="utf-8") as f:
            words |= {w.strip() for w in f if w.strip()}
        _VOCAB["english"] = words
        _VOCAB["hindi"] = {h for h in HINDI_HINTS if h not in words}
    return _VOCAB["english"], _VOCAB["hindi"]


def is_english(text):
    """True for a sentence that is clearly English: almost every word is an English
    word and none is distinctly Hindi. Hinglish and Hindi sentences return False."""
    toks = re.findall(r"[a-z]+", text.lower())
    if len(toks) < 2:
        return False
    english, hindi = _vocab()
    if any(t in hindi for t in toks):
        return False
    return sum(t in english for t in toks) >= 0.85 * len(toks)


def hindi_markers(text):
    """How many distinctly Hindi words (hai, kya, nahi…) the text has."""
    from .formatter import HINDI_HINTS
    return sum(t in HINDI_HINTS for t in re.findall(r"[a-z]+", text.lower()))


def is_pure_hindi(text):
    """True for a mostly-Hindi sentence (at most 30% English words), which the Hindi
    model transcribes better. English words are kept from the Hinglish model's
    version when the two are merged (see merge_english)."""
    from .formatter import HINDI_HINTS
    toks = re.findall(r"[a-z]+", text.lower())
    if len(toks) < 3:
        return False
    english, hindi = _vocab()
    markers = sum(t in HINDI_HINTS for t in toks)
    english_words = sum(1 for t in toks if t in english and t not in HINDI_HINTS and len(t) > 3)
    return markers >= 2 and english_words <= 0.3 * len(toks)


def _skel(word):
    w = re.sub(r"[^a-z]", "", word.lower())
    w = w.replace("ph", "f").replace("w", "v").replace("z", "j").replace("q", "k").replace("x", "ks")
    w = w.replace("ch", "c").replace("h", "")
    w = re.sub(r"[aeiouy]", "", w)
    return re.sub(r"(.)\1+", r"\1", w)


def _close(a, b):
    """Same-sounding: consonant skeletons within one edit."""
    if a == b:
        return True
    if min(len(a), len(b)) <= 2 or abs(len(a) - len(b)) > 1:
        return False  # tiny skeletons ("hai" -> "") must match exactly
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j - 1] + (ca != cb), prev[j] + 1, cur[j - 1] + 1)
        prev = cur
    return prev[-1] <= max(1, len(a) // 4)


def keeps_words(alt, out, floor=0.6, english_floor=0.6):
    """False when `out` (online text) drops or rewrites words the offline model clearly heard.
    The online LLM sometimes translates a code-mixed sentence ("make a deck of sort this way" ->
    "ek deck bana is tarah"); the offline text keeps the speaker's own mix, so it is the witness.
    Compares each distinct content word (4+ letters) by sound, for all words and for the
    English ones on their own (English turning into Hindi is the usual damage)."""
    from .formatter import ENGLISH_HINTS, HINDI_HINTS
    english, _ = _vocab()
    src = sorted({w for w in re.findall(r"[a-z']+", alt.lower())
                  if len(w) >= 4 and w not in ENGLISH_HINTS and w not in HINDI_HINTS})
    have = [_skel(w) for w in re.findall(r"[a-z']+", out.lower())]

    def share(words):
        return sum(1 for w in words if any(_close(_skel(w), h) for h in have)) / len(words)

    if len(src) >= 3 and share(src) < floor:
        return False
    eng = [w for w in src if w in english]
    return len(eng) < 3 or share(eng) >= english_floor


def merge_english(hinglish, hindi_roman):
    """Hindi model's words, merged with the Hinglish model's version:
      * where the Hinglish model wrote a real English word, it stays ("budget", not "bajat");
      * words the Hindi model adds before the first / after the last word the Hinglish
        model heard are dropped (the Hindi model can invent a trailing clause);
      * stray single letters are dropped."""
    from .formatter import HINDI_HINTS
    english, _ = _vocab()
    a = hinglish.split()
    b = [w for w in hindi_roman.split() if len(re.sub(r"\W", "", w)) > 1 or w.lower() in ("i", "a")]
    ka = [_skel(w) for w in a]
    kb = [_skel(w) for w in b]
    n, m = len(a), len(b)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j - 1] + (0 if _close(ka[i - 1], kb[j - 1]) else 1), d[i - 1][j] + 1, d[i][j - 1] + 1)
    ops, i, j = [], n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (0 if _close(ka[i - 1], kb[j - 1]) else 1):
            ops.append(("pair", a[i - 1], b[j - 1]))
            i, j = i - 1, j - 1
        elif j and (not i or d[i][j] == d[i][j - 1] + 1):
            ops.append(("hindi_only", None, b[j - 1]))
            j -= 1
        else:
            ops.append(("hinglish_only", a[i - 1], None))
            i -= 1
    ops.reverse()
    paired = [k for k, o in enumerate(ops) if o[0] == "pair"]
    if not paired:
        return hinglish
    out = []
    for k, (kind, wa, wb) in enumerate(ops):
        if kind == "hindi_only":
            if paired[0] < k < paired[-1]:
                out.append(wb)      # inside the sentence: a word the Hinglish model missed
            continue                # before/after everything it heard: invented, drop
        if kind == "hinglish_only":
            core = re.sub(r"\W", "", wa.lower())
            if core in english and core not in HINDI_HINTS:
                out.append(re.sub(r"[.,!?]+$", "", wa))
            continue
        core = re.sub(r"\W", "", wa.lower())
        keep_a = core in english and core not in HINDI_HINTS and len(core) > 2
        out.append(re.sub(r"[.,!?]+$", "", wa) if keep_a else wb)
    return " ".join(out)


def join(parts):
    return " ".join(p.strip() for p in parts if p and p.strip())


def speech_regions(audio, pause_ms=500, pad_ms=200):
    """(start, end) sample ranges that contain speech (Silero VAD). Silence and
    noise never reach the model, which is what stops Whisper inventing words."""
    if len(audio) < RATE // 4:
        return []
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    opts = VadOptions(min_silence_duration_ms=pause_ms, speech_pad_ms=pad_ms, min_speech_duration_ms=250)
    return [(r["start"], r["end"]) for r in get_speech_timestamps(audio, opts)]


class VoiceLevel:
    """Tracks how loud the user's own voice is, so much quieter speech (someone else
    in the room, a TV) can be muted before transcription."""
    # Speech whose loudness peaks are under 25% of the user's typical peaks is background.
    # Tuned on real recordings: 0% of a single speaker's speech muted at +-6 dB
    # variation, while a background talker at a third of the volume is muted.
    RATIO = 0.25

    def __init__(self):
        self.levels = []

    @staticmethod
    def rms(audio):
        """Loudness peaks: 90th percentile of 20 ms frame loudness (soft trailing
        words and short pieces don't drag it down the way a plain average does)."""
        a = audio - audio.mean() if len(audio) else audio
        f = RATE // 50
        n = len(a) // f
        if n == 0:
            return float(np.sqrt(np.mean(a * a))) if len(a) else 0.0
        frames = np.sqrt((a[:n * f].reshape(n, f) ** 2).mean(axis=1))
        return float(np.percentile(frames, 90))

    def mute_background(self, audio, regions, learn=True):
        """Returns (audio with background regions zeroed, regions kept)."""
        if not regions:
            return audio, regions
        lv = [self.rms(audio[s:e]) for s, e in regions]
        ref = float(np.median(self.levels[-30:])) if len(self.levels) >= 3 else max(lv)
        keep, out = [], audio
        for (s, e), level in zip(regions, lv):
            if level < self.RATIO * ref:
                if out is audio:
                    out = audio.copy()
                out[s:e] = 0.0
            else:
                keep.append((s, e))
                if learn:
                    self.levels.append(level)
        return out, keep


class AudioBuffer:
    """Growing audio store that can forget audio which has already been transcribed,
    so a 30-minute dictation doesn't keep (or copy) 30 minutes of samples."""

    def __init__(self):
        self.buf = np.zeros(RATE * 30, np.float32)
        self.base = 0   # absolute sample index of buf[0]
        self.n = 0      # absolute number of samples received
        self.lock = threading.Lock()

    def append(self, chunk):
        with self.lock:
            end = self.n - self.base + len(chunk)
            if end > len(self.buf):
                grown = np.zeros(max(end, len(self.buf) * 2), np.float32)
                grown[:self.n - self.base] = self.buf[:self.n - self.base]
                self.buf = grown
            self.buf[self.n - self.base:end] = chunk
            self.n += len(chunk)

    def since(self, start):
        with self.lock:
            return self.buf[max(0, start - self.base):self.n - self.base].copy()

    def forget_before(self, start):
        with self.lock:
            drop = start - self.base
            if drop > RATE * 10:
                keep = self.n - start
                self.buf[:keep] = self.buf[drop:drop + keep]
                self.base = start


class StreamingSession:
    """Collects mic audio, shows a live transcript, and produces the final text.

    Works sentence by sentence, like Wispr Flow:
      * Silero VAD finds speech; silence never reaches the model.
      * When you pause (PAUSE s), everything said so far is transcribed once at
        full quality and frozen. It is never rewritten again.
      * Only the sentence you are saying now is re-decoded for the live text.
      * Talking non-stop for MAX_UTTERANCE s forces a freeze at the quietest moment.
    Dictation length is not capped.
    """
    STEP = 0.5            # seconds of new audio between live decodes
    PAUSE = 0.6           # silence that ends a sentence
    MAX_UTTERANCE = 20.0  # longest stretch without a freeze
    IDLE_KEEP = 1.0       # silence kept at the start of the window
    CLOUD_MIN = 12.0      # seconds of speech per online request (Groq bills at least 10 s each)
    CLOUD_WAIT = 12.0     # longest wait for the online text after you stop
    REFINE_WAIT = 3.0     # longest wait for offline re-checks after you stop (the rest keep their first text)

    def __init__(self, transcriber, on_partial=None, hotwords=None, live=True, ignore_background=True,
                 cloud=None, words=None):
        self.t = transcriber
        # online engine (bolo.cloud.Cloud): frozen sentences are sent in groups of CLOUD_MIN s;
        # its text replaces the offline text of the group. Any failure keeps the offline text.
        self.cloud = cloud if cloud is not None and cloud.available else None
        self.words = words or []
        self.cloud_min = getattr(cloud, "group_s", self.CLOUD_MIN)   # Gemini's free tier allows 3 requests/min/model
        self.pending, self.pending_s = [], 0.0
        self.cloud_prev = ""
        self.cloud_used = self.cloud_failed = 0
        self.cloud_q = queue.Queue()
        if self.cloud:
            threading.Thread(target=self._cloud_worker, daemon=True).start()
        self.voice = VoiceLevel() if ignore_background else None
        self.learned = set()  # region starts (absolute) already counted in the voice level
        self.on_partial = on_partial or (lambda text: None)
        self.hotwords = hotwords
        self.live = live
        self.buf = AudioBuffer()
        self.window_start = 0       # absolute sample index where the unfrozen window starts
        self.committed = []
        self.current = ""
        self.partial = ""
        self.commits = 0
        self.refined = 0
        self.freeze_log = []   # (start_s, end_s, text) of every frozen piece, for diagnostics
        self.state = threading.Lock()  # guards self.committed (live loop vs English refiner)
        self.refine_q = queue.Queue()
        self.refine_stop = False
        threading.Thread(target=self._refiner, daemon=True).start()
        self.running = True
        self.lock = threading.Lock()  # one decoder pass at a time (live loop vs finish)
        self.wake = threading.Event()
        self.worker = threading.Thread(target=self._loop, daemon=True)
        self.worker.start()

    def feed(self, chunk):
        self.buf.append(chunk)
        self.wake.set()

    def audio(self, start=0):
        return self.buf.since(start)

    @property
    def n(self):
        return self.buf.n

    @property
    def duration(self):
        return self.buf.n / RATE

    def _freeze(self, window, upto):
        """Transcribes window[:upto] for good and moves the window past it."""
        text = join(s[2] for s in self.t.transcribe(window[:upto], final=True, hotwords=self.hotwords))
        self.freeze_log.append((self.window_start / RATE, (self.window_start + upto) / RATE, text))
        if text:
            with self.state:
                self.committed.append(text)
                idx = len(self.committed) - 1
            if self.cloud:
                self.pending.append((idx, window[:upto].copy(), text))
                self.pending_s += upto / RATE
                if self.pending_s >= self.cloud_min:
                    self._send()
            elif self.t.english is not None or self.t.hindi is not None:
                # the English / Hindi model re-checks it in the background; the live text keeps going
                self.refine_q.put((idx, window[:upto].copy(), text))
        self.commits += 1
        self.window_start += upto
        self.buf.forget_before(self.window_start)

    def _clean(self, window, regions):
        """Mutes background voices (quieter than the user) in the window."""
        if self.voice is None or not regions:
            return window, regions
        new = [r for r in regions if r[1] + self.PAUSE * RATE <= len(window)
               and (self.window_start + r[0]) not in self.learned]
        for r in new:
            self.learned.add(self.window_start + r[0])
        cleaned, keep = self.voice.mute_background(window, regions, learn=False)
        for r in new:
            if r in keep:
                self.voice.levels.append(self.voice.rms(window[r[0]:r[1]]))
        return cleaned, keep

    def _step(self):
        window = self.audio(self.window_start)
        window, regions = self._clean(window, speech_regions(window))
        if not regions:
            # only silence so far: drop it, show nothing new
            if len(window) > (self.IDLE_KEEP + 2) * RATE:
                self.window_start += len(window) - int(self.IDLE_KEEP * RATE)
                self.buf.forget_before(self.window_start)
            self.current = ""
            return
        closed = [r for r in regions if r[1] + self.PAUSE * RATE <= len(window)]
        if closed:
            self._freeze(window, closed[-1][1])
        elif len(window) - regions[0][0] > self.MAX_UTTERANCE * RATE:
            cut = find_cut(window, regions[0][0] + MIN_CHUNK * RATE, len(window) - int(1.5 * RATE))
            self._freeze(window, cut)
        else:
            self.current = join(s[2] for s in self.t.transcribe(window[max(0, regions[0][0]):],
                                                                hotwords=self.hotwords))
            return
        # after a freeze, decode whatever speech is left for the live line
        window = self.audio(self.window_start)
        window, regions = self._clean(window, speech_regions(window))
        self.current = join(s[2] for s in self.t.transcribe(window[regions[0][0]:], hotwords=self.hotwords)) \
            if regions else ""

    def _loop(self):
        decoded_at = 0
        while self.running:
            self.wake.wait(0.2)
            self.wake.clear()
            if not self.running or not self.live or self.n - decoded_at < self.STEP * RATE:
                continue
            decoded_at = self.n
            with self.lock:
                if not self.running:
                    break
                self._step()
            self._publish()

    def _publish(self):
        with self.state:
            partial = join(self.committed + [self.current])
        if partial != self.partial and (partial or not self.partial):
            self.partial = partial
            self.on_partial(partial)

    def _refiner(self):
        while True:
            item = self.refine_q.get()
            try:
                if item is None:
                    return
                idx, audio, text = item
                if self.refine_stop:
                    continue
                better = self.t.refine(audio, text, self.hotwords)
                if better != text:
                    with self.state:
                        self.committed[idx] = better
                    self.refined += 1
                    if self.running:
                        self._publish()
            finally:
                self.refine_q.task_done()

    # online engine
    def _send(self):
        group, self.pending, self.pending_s = self.pending, [], 0.0
        if group:
            self.cloud_q.put(group)

    def _cloud_worker(self):
        while True:
            group = self.cloud_q.get()
            try:
                if group is None:
                    return
                text = self._cloud_text(group)
                if text is None:
                    # offline fallback: the local re-do models, sentence by sentence
                    self.cloud_failed += 1
                    for idx, audio, t in group:
                        better = self.t.refine(audio, t, self.hotwords)
                        with self.state:
                            self.committed[idx] = better
                else:
                    self.cloud_used += 1
                    with self.state:
                        self.committed[group[0][0]] = text
                        for idx, _, _ in group[1:]:
                            self.committed[idx] = ""
                if self.running:
                    self._publish()
            except Exception:
                import traceback
                traceback.print_exc()
            finally:
                self.cloud_q.task_done()

    def _cloud_text(self, group):
        """The group's text from the online engine, or None (keep the offline text)."""
        gap = np.zeros(int(0.3 * RATE), np.float32)
        audio = np.concatenate([x for _, a, _ in group for x in (a, gap)])
        out = online_text(self.cloud, audio, join(t for _, _, t in group), self.cloud_prev, self.words)
        if out:
            self.cloud_prev = out
        return out

    def finish(self):
        """Stops live decoding and returns the full transcript (raw, unformatted)."""
        self.running = False
        self.wake.set()
        self.worker.join()
        with self.lock:
            tail_audio = self.audio(self.window_start)
            if self.voice is not None:
                tail_audio, _ = self.voice.mute_background(tail_audio, speech_regions(tail_audio), learn=False)
            # the last words are re-checked like every other sentence (below, within REFINE_WAIT),
            # not before it: a Hindi re-check alone takes ~8 s on a laptop CPU
            tail = transcribe_file(self.t, tail_audio, self.hotwords, refine=False)
        if not self.cloud and tail and (self.t.english is not None or self.t.hindi is not None):
            with self.state:
                self.committed.append(tail)
                self.refine_q.put((len(self.committed) - 1, tail_audio, tail))
            tail = ""
        if self.cloud:
            if tail:
                with self.state:
                    self.committed.append(tail)
                    self.pending.append((len(self.committed) - 1, tail_audio, tail))
                tail = ""
            self._send()
            deadline = time.monotonic() + self.CLOUD_WAIT
            while self.cloud_q.unfinished_tasks and time.monotonic() < deadline:
                time.sleep(0.05)
            self.cloud_q.put(None)
        deadline = time.monotonic() + self.REFINE_WAIT
        while self.refine_q.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
        self.refine_stop = True   # sentences still waiting keep the Hinglish model's text
        self.refine_q.put(None)
        with self.state:
            return join(self.committed + [tail])

    def cancel(self):
        self.running = False
        self.wake.set()
        self.refine_q.put(None)
        self.cloud_q.put(None)


def find_cut(audio, lo, hi):
    """Sample index of the quietest 300 ms stretch between lo and hi (a pause between words)."""
    lo, hi = int(lo), int(min(hi, len(audio)))
    if hi - lo < RATE // 2:
        return hi
    frame = RATE // 50  # 20 ms
    seg = audio[lo:hi]
    seg = seg - seg.mean()
    n = len(seg) // frame
    energy = np.sqrt((seg[:n * frame].reshape(n, frame) ** 2).mean(axis=1))
    smooth = np.convolve(energy, np.ones(15) / 15, mode="same")
    return lo + int(np.argmin(smooth[7:-7]) + 7) * frame + frame // 2 if n > 20 else hi


def transcribe_file(transcriber, audio, hotwords=None, refine=True):
    """Transcribes audio of any length: speech only (VAD), in chunks of at most
    MAX_CHUNK seconds that end at pauses. The Hinglish model emits no
    timestamps, so Whisper's own 30 s seeking would cut words in half."""
    chunks, cur = [], None
    for s, e in speech_regions(audio, pause_ms=400):
        if cur and e - cur[0] <= MAX_CHUNK * RATE:
            cur[1] = e
        else:
            if cur:
                chunks.append(cur)
            cur = [s, e]
    if cur:
        chunks.append(cur)
    out = []
    for s, e in chunks:
        while e - s > MAX_CHUNK * RATE:  # one very long breathless stretch
            cut = find_cut(audio, s + MIN_CHUNK * RATE, s + MAX_CHUNK * RATE)
            out.append(_final(transcriber, audio[s:cut], hotwords, refine))
            s = cut
        out.append(_final(transcriber, audio[s:e], hotwords, refine))
    return join(out)


def _final(transcriber, audio, hotwords, refine=True):
    text = join(x[2] for x in transcriber.transcribe(audio, final=True, hotwords=hotwords))
    return transcriber.refine(audio, text, hotwords) if refine else text


def online_text(cloud, audio, alt, previous="", words=()):
    """Text for `audio` from the online engine (Whisper large-v3, then the LLM for Hindi/Hinglish),
    or None to keep the offline text. `alt` is the offline (Hinglish model) text of the same audio:
    it picks the language (like Wispr Flow's per-chunk language) and helps the LLM."""
    from .cloud import DEVANAGARI
    from .romanize import romanize
    if hasattr(cloud, "direct"):
        # Gemini: audio in, finished Roman-letter Hinglish out, in one request
        raw = cloud.direct(audio, list(words), previous)
        if raw is None:
            return None
        raw = clean_text(raw)
        if not raw:
            return None
        if DEVANAGARI.search(raw):
            raw = romanize(raw)
        out = plain_punctuation(raw)
        n, m = len(alt.split()), len(out.split())
        if not (0.6 * n - 1 <= m <= 1.5 * n + 2):     # a different amount of speech: not this audio
            return None
        return out if keeps_words(alt, out) else None
    lang = "en" if is_english(alt) else "hi"
    prompt = ", ".join(words)[:400] or None
    raw = cloud.transcribe(audio, language=lang, prompt=prompt)
    if raw is None:
        return None
    raw = clean_text(raw, prompt)
    if not raw:
        return None   # online heard nothing where offline heard words: keep offline
    if lang == "en" and not DEVANAGARI.search(raw):
        return plain_punctuation(raw) if keeps_words(alt, raw) else None
    out = cloud.format(raw, alt=alt, previous=previous, words=list(words), language="hi")
    if out is None:
        # no LLM: romanise it ourselves and keep the English words the offline model heard
        roman = collapse_loops(" ".join(romanize(raw).replace(".", " ").split()))
        n_old, n_new = len(alt.split()), len(roman.split())
        if not roman or DEVANAGARI.search(roman) or not (0.6 * n_old <= n_new <= n_old + 2):
            return None
        out = merge_english(alt, roman)
    return plain_punctuation(out) if keeps_words(alt, out) else None


PUNCT = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": " - ",
                       "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...",
                       "\u00a0": " ", "\u202f": " ", "\u0964": "."})


def plain_punctuation(text):
    """Typographic dashes, quotes and spaces (LLMs love them) as plain keyboard characters."""
    return " ".join(text.translate(PUNCT).split())


def clean_text(text, prompt=None):
    """The same filters as the offline decoder, for text from the online engine."""
    text = BRACKETED.sub(" ", text).strip()
    if not text or NOISE_ONLY.match(text) or HALLUCINATIONS.match(text):
        return ""
    said = set(re.findall(r"\w+", text.lower()))
    prompt_words = set(re.findall(r"\w+", (prompt or "").lower()))
    if prompt_words and said and said <= prompt_words:
        return ""
    return collapse_loops(" ".join(text.split()))


def warm_up(transcriber):
    t = time.time()
    transcriber.transcribe(np.zeros(RATE, np.float32))
    return time.time() - t
