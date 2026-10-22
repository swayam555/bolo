"""Real-speech dictation test: real human Hindi (Google FLEURS) and Indian-accented
English (AI4Bharat Svarah) recordings, played into Bolo's engine in real time
with what a laptop mic hears in between: the start chime leaking in, pauses,
long silences with room hiss and keyboard clicks, varying loudness, DC offset.

Every output word is accounted for: correct, substituted, missing, or extra
(made up), and words that appeared while nobody was speaking are listed.

  python tests/long/realtest.py --minutes 10 --out tests/long/reports/real10.json

Hindi references are Devanagari and Bolo writes Roman letters with free
spelling, so both sides are compared as consonant skeletons (chahiye =
chaahie = चाहिए). Scores measure what was heard, not spelling.
"""
import argparse
import glob
import json
import random
import re
import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from indic_transliteration import sanscript  # noqa: E402

from bolo import sounds  # noqa: E402
from bolo.audio import CHUNK, RATE, LevelMeter, load_wav  # noqa: E402
from bolo.config import DEFAULTS  # noqa: E402
from bolo.engine import StreamingSession, Transcriber  # noqa: E402
from bolo.formatter import format_text  # noqa: E402

DATA = Path.home() / ".cache" / "bolo-accent"


def skeleton(word):
    w = word.lower()
    w = re.sub(r"[^a-z]", "", w)
    w = w.replace("ph", "f").replace("w", "v").replace("z", "j").replace("q", "k").replace("x", "ks")
    w = w.replace("c", "k") if "ch" not in w else w.replace("ch", "c")
    w = w.replace("h", "")
    w = re.sub(r"[aeiouy]", "", w)
    w = re.sub(r"(.)\1+", r"\1", w)
    return w


def words_of(text, devanagari=False):
    if devanagari:
        text = sanscript.transliterate(text, sanscript.DEVANAGARI, sanscript.ITRANS)
        text = text.replace(".n", "n").replace("M", "n").replace("~N", "n")
    return [w for w in re.findall(r"[A-Za-z']+|\d+", text)]


def load_clips():
    clips = []
    for line in (DATA / "fleurs" / "dev.tsv").read_text().splitlines():
        cols = line.split("\t")
        if len(cols) > 2 and (DATA / "fleurs" / "wav" / cols[1]).exists():
            clips.append(("hi", DATA / "fleurs" / "wav" / cols[1], words_of(cols[2], devanagari=True)))
    mucs = DATA / "mucs" / "clips"
    if (mucs / "refs.tsv").exists():   # real code-mixed Hinglish (OpenSLR-104 / MUCS 2021)
        for line in (mucs / "refs.tsv").read_text(encoding="utf-8").splitlines():
            uid, ref = line.split("\t", 1)
            clips.append(("mix", mucs / f"{uid}.wav", words_of(ref, devanagari=True)))
    for wav in glob.glob(str(DATA / "svarah" / "*.wav")):
        ref = Path(wav[:-4] + ".txt").read_text().strip().split("\t")[-1]
        clips.append(("en", Path(wav), words_of(ref)))
    return clips


def room_noise(n, rng):
    """Hiss plus the odd keyboard click."""
    white = rng.standard_normal(n).astype(np.float32)
    pink = np.cumsum(white) * 0.002
    pink -= np.convolve(pink, np.ones(4000) / 4000, mode="same")   # keep it from drifting
    noise = white * 0.002 + pink * 0.01
    for _ in range(int(n / RATE / 2.5)):  # a click every ~2.5 s
        at = rng.integers(0, max(1, n - 400))
        click = np.exp(-np.arange(400) / 40.0).astype(np.float32) * rng.uniform(0.02, 0.08)
        noise[at:at + 400] += click * np.sign(rng.standard_normal(400)).astype(np.float32)
    return noise


def build(minutes, seed):
    rng = np.random.default_rng(seed)
    r = random.Random(seed)
    clips = load_clips()
    hi = [c for c in clips if c[0] in ("hi", "mix")]
    en = [c for c in clips if c[0] == "en"]
    parts, events, total = [], [], 0

    def add(a, kind, info=None):
        nonlocal total
        events.append((kind, total / RATE, (total + len(a)) / RATE, info))
        parts.append(a.astype(np.float32))
        total += len(a)

    # the start chime leaking into the mic (as from laptop speakers), then the user starts talking
    import wave
    with wave.open(str(sounds._path("start"))) as w:
        c44 = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    chime = np.interp(np.arange(0, len(c44), 44100 / RATE), np.arange(len(c44)), c44).astype(np.float32)
    lead = room_noise(int(1.0 * RATE), rng)
    lead[:len(chime)] += chime * 0.4
    add(lead, "silence", "start chime + room")
    next_gap = r.uniform(90, 150)
    order = []
    while total < minutes * 60 * RATE:
        if not order:
            order = r.sample(hi, len(hi)) + r.sample(en, len(en))
            r.shuffle(order)
        lang, path, ref = order.pop()
        a = load_wav(path)
        idx = np.nonzero(np.abs(a) > 0.01)[0]
        if len(idx):
            a = a[max(0, idx[0] - 1600):idx[-1] + 1600]
        # one speaker at one mic: levelled to one loudness, with +-6 dB natural variation
        from bolo.engine import VoiceLevel
        a = a * (0.05 / max(1e-4, VoiceLevel.rms(a))) * 10 ** (r.uniform(-6, 6) / 20)
        a = a + room_noise(len(a), rng)
        add(a, "speech", {"lang": lang, "file": path.name, "ref": ref})
        if total / RATE > next_gap:
            add(room_noise(int(r.uniform(10, 25) * RATE), rng), "silence", "long silence")
            next_gap = total / RATE + r.uniform(90, 150)
        else:
            add(room_noise(int(r.uniform(0.4, 2.5) * RATE), rng), "pause")
    audio = np.concatenate(parts) + 0.126
    return audio, events


def align(ref, hyp):
    """Word alignment with backtrace: list of (op, ref_word, hyp_word)."""
    n, m = len(ref), len(hyp)
    d = np.zeros((n + 1, m + 1), np.int32)
    d[:, 0] = np.arange(n + 1)
    d[0, :] = np.arange(m + 1)
    rs, hs = [skeleton(w) for w in ref], [skeleton(w) for w in hyp]
    for i in range(1, n + 1):
        ri = rs[i - 1]
        row, prev = d[i], d[i - 1]
        for j in range(1, m + 1):
            row[j] = min(prev[j - 1] + (ri != hs[j - 1]), prev[j] + 1, row[j - 1] + 1)
    ops, i, j = [], n, m
    while i or j:
        if i and j and d[i, j] == d[i - 1, j - 1] + (rs[i - 1] != hs[j - 1]):
            ops.append(("ok" if rs[i - 1] == hs[j - 1] else "sub", ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i and d[i, j] == d[i - 1, j] + 1:
            ops.append(("miss", ref[i - 1], None))
            i -= 1
        else:
            ops.append(("extra", None, hyp[j - 1]))
            j -= 1
    return ops[::-1]


def run(minutes, seed, out, speed=1.0, online=False, hindi=True):
    audio, events = build(minutes, seed)
    # exactly what ships: Hinglish model + English and Hindi re-check models (+ the online engine)
    t = Transcriber("swift", DEFAULTS["cpu_threads"], english=DEFAULTS["english_model"],
                    hindi=DEFAULTS["hindi_model"] if hindi else None)
    cloud = None
    if online:
        from bolo.cloud import Cloud
        cloud = Cloud()
        assert cloud.key, "no Groq key"
    updates = []
    pos = {"n": 0}
    t0 = time.monotonic()
    session = StreamingSession(t, on_partial=lambda text: updates.append((pos["n"] / RATE, text)), cloud=cloud)
    meter = LevelMeter()
    for i in range(0, len(audio), CHUNK):
        chunk, _ = meter.process(audio[i:i + CHUNK], time.monotonic())
        session.feed(chunk.astype(np.float32))
        pos["n"] = i + CHUNK
        delay = t0 + (i + CHUNK) / RATE / speed - time.monotonic()
        if delay > 0:
            time.sleep(delay)
    stop = time.monotonic()
    raw = session.finish()
    finish = time.monotonic() - stop
    final = format_text(raw, {**DEFAULTS, "numbers_as_words": False}).text

    ref = [w for e in events if e[0] == "speech" for w in e[3]["ref"]]
    hyp = words_of(final)
    ops = align(ref, hyp)
    count = {k: sum(1 for o in ops if o[0] == k) for k in ("ok", "sub", "miss", "extra")}
    # extra words with context, to see what kind of words get made up
    extras = []
    for k, o in enumerate(ops):
        if o[0] == "extra":
            ctx = " ".join((x[2] or "_") for x in ops[max(0, k - 3):k + 4] if x[2] or x[1])
            extras.append(f"{o[2]}  ←  …{ctx}…")

    quiet = [(s + 2.5, e) for kind, s, e, _ in events if kind == "silence" and e - s > 3]
    quiet.insert(0, (0.0, events[0][2]))  # the chime lead-in
    invented = []
    for k in range(1, len(updates)):
        at, text = updates[k]
        if any(s <= at <= e for s, e in quiet):
            a, b = words_of(updates[k - 1][1]), words_of(text)
            if len(b) > len(a):
                invented.append((round(at, 1), " ".join(b[len(a):])))
    first_text = next((u for u in updates if u[1].strip()), (None, ""))

    nref = max(1, len(ref))
    by_lang = {}
    for lang in ("hi", "mix", "en"):
        r_l = [w for e in events if e[0] == "speech" and e[3]["lang"] == lang for w in e[3]["ref"]]
        by_lang[lang] = len(r_l)
    # which audio produced each frozen piece: speech, pause, or silence?
    pieces = []
    for s0, s1, text in session.freeze_log:
        if not text:
            continue
        overlap = {}
        for kind, a, b, info in events:
            o = min(s1, b) - max(s0, a)
            if o > 0:
                key = kind if kind != "speech" else "speech"
                overlap[key] = overlap.get(key, 0) + o
        speech = overlap.get("speech", 0)
        pieces.append({"t": round(s0, 1), "text": text, "speech_s": round(speech, 2),
                       "other_s": round(sum(v for k, v in overlap.items() if k != "speech"), 2)})
    suspicious = [p for p in pieces if p["speech_s"] < 0.3]
    report_extra = {"pieces_without_speech": suspicious, "pieces": len(pieces)}
    report = {**report_extra,
        "minutes": minutes, "seed": seed, "audio_seconds": round(len(audio) / RATE, 1),
        "clips_hindi": sum(1 for e in events if e[0] == "speech" and e[3]["lang"] == "hi"),
        "clips_hinglish": sum(1 for e in events if e[0] == "speech" and e[3]["lang"] == "mix"),
        "clips_english": sum(1 for e in events if e[0] == "speech" and e[3]["lang"] == "en"),
        "ref_words": len(ref), "ref_words_by_lang": by_lang, "out_words": len(hyp),
        "correct": count["ok"], "substituted": count["sub"], "missing": count["miss"], "extra": count["extra"],
        "word_error_rate": round((count["sub"] + count["miss"] + count["extra"]) / nref, 4),
        "made_up_word_rate": round(count["extra"] / nref, 4),
        "words_invented_in_silence": sum(len(x[1].split()) for x in invented),
        "invented_in_silence": invented[:20],
        "first_text_at_seconds": first_text[0], "first_text": first_text[1][:80],
        "extra_words": extras[:60],
        "finish_seconds_after_stop": round(finish, 2),
        "peak_memory_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
        "engine": "online" if online else "offline",
        "online_groups_used": session.cloud_used, "online_groups_failed": session.cloud_failed,
        "online_error": cloud.last_error if cloud else None,
        "final_text_start": final[:500],
    }
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k not in ("extra_words", "final_text_start")},
                     ensure_ascii=False, indent=1))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--out", default="real-report.json")
    ap.add_argument("--online", action="store_true", help="use the Groq online engine (needs a key)")
    ap.add_argument("--no-hindi", action="store_true", help="without the Hindi re-check model")
    a = ap.parse_args()
    run(a.minutes, a.seed, a.out, a.speed, a.online, not a.no_hindi)
