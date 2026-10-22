"""Long-dictation test: plays a scripted 10-30 minute session into Bolo's engine
in real time, exactly like the microphone does, and measures what comes out.

  python tests/long/longtest.py prepare            # TTS + reference text per sentence (cached)
  python tests/long/longtest.py run --minutes 10   # real-time session, prints and saves a report

The reference for each sentence is what the model writes for that clip on its
own, so the scores measure what streaming adds or loses, not TTS quirks.
"""
import argparse
import json
import random
import re
import resource
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bolo.audio import CHUNK, RATE, LevelMeter, load_wav  # noqa: E402
from bolo.config import DEFAULTS  # noqa: E402
from bolo.engine import StreamingSession, Transcriber, transcribe_file  # noqa: E402
from bolo.formatter import format_text  # noqa: E402

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache" / "bolo-longtest"


def sentences():
    out = []
    for line in (HERE / "script.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            lang, text = line.split("|", 1)
            out.append((lang, text.strip()))
    return out


def prepare():
    CACHE.mkdir(parents=True, exist_ok=True)
    refs_path = CACHE / "refs.json"
    refs = json.loads(refs_path.read_text()) if refs_path.exists() else {}
    t = Transcriber("swift", 8, english=DEFAULTS["english_model"])
    for i, (lang, text) in enumerate(sentences()):
        wav = CACHE / f"{i:03d}.wav"
        if not wav.exists():
            mp3 = CACHE / f"{i:03d}.mp3"
            subprocess.run(["curl", "-s", "-A", "Mozilla/5.0", "-G", "https://translate.google.com/translate_tts",
                            "--data-urlencode", "ie=UTF-8", "--data-urlencode", "client=tw-ob",
                            "--data-urlencode", f"tl={lang}", "--data-urlencode", f"q={text}", "-o", str(mp3)],
                           check=True, timeout=30)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp3), "-ar", "16000", "-ac", "1",
                            "-sample_fmt", "s16", str(wav)], check=True, timeout=30)
            mp3.unlink()
            time.sleep(0.4)
        if str(i) not in refs:
            refs[str(i)] = transcribe_file(t, load_wav(wav))
            print(f"{i:3d} {refs[str(i)]}")
    refs_path.write_text(json.dumps(refs, ensure_ascii=False, indent=1))
    print(f"{len(refs)} sentences ready in {CACHE}")


def build(minutes, seed):
    """A session: sentences with natural pauses, long silences every ~2 minutes,
    background noise and the DC offset this laptop's mic has."""
    rng = random.Random(seed)
    refs = json.loads((CACHE / "refs.json").read_text())
    clips = {i: load_wav(CACHE / f"{i:03d}.wav") for i in range(len(refs))}
    order = list(clips)
    parts, ref_words, events = [], [], []
    total, next_silence = 0, rng.uniform(90, 150) * RATE
    trimmed = {}
    for i, a in clips.items():  # TTS clips carry their own leading/trailing silence; trim it
        idx = np.nonzero(np.abs(a) > 0.01)[0]
        trimmed[i] = a[max(0, idx[0] - 800):idx[-1] + 800] if len(idx) else a
    while total < minutes * 60 * RATE:
        rng.shuffle(order)
        for i in order:
            if total >= minutes * 60 * RATE:
                break
            a = trimmed[i]
            events.append(("speech", total / RATE, (total + len(a)) / RATE, i))
            parts.append(a)
            ref_words.append(format_text(refs[str(i)], DEFAULTS).text)
            total += len(a)
            if total >= next_silence:
                gap = int(rng.uniform(10, 25) * RATE)
                events.append(("silence", total / RATE, (total + gap) / RATE, None))
                next_silence = total + gap + rng.uniform(90, 150) * RATE
            else:
                # mostly normal pauses, sometimes a short breath inside a thought
                gap = int((rng.uniform(0.25, 0.5) if rng.random() < 0.25 else rng.uniform(0.7, 2.0)) * RATE)
            parts.append(np.zeros(gap, np.float32))
            total += gap
    audio = np.concatenate(parts)
    noise = np.random.default_rng(seed).standard_normal(len(audio)).astype(np.float32) * 0.003
    return audio + noise + 0.126, " ".join(ref_words), events


def words(text):
    return re.findall(r"[a-z0-9']+", text.lower())


def align(ref, hyp):
    """Word-level edit distance with counts of substitutions, deletions, insertions."""
    n, m = len(ref), len(hyp)
    prev = list(range(m + 1))
    ops = [(0, 0, j) for j in range(m + 1)]  # (substitutions, deletions, insertions) per cell
    for i in range(1, n + 1):
        cur = [i] + [0] * m
        cops = [(0, i, 0)] + [None] * m
        r = ref[i - 1]
        for j in range(1, m + 1):
            if r == hyp[j - 1]:
                cur[j], cops[j] = prev[j - 1], ops[j - 1]
                continue
            s, d, ins = prev[j - 1] + 1, prev[j] + 1, cur[j - 1] + 1
            if s <= d and s <= ins:
                o = ops[j - 1]
                cur[j], cops[j] = s, (o[0] + 1, o[1], o[2])
            elif d <= ins:
                o = ops[j]
                cur[j], cops[j] = d, (o[0], o[1] + 1, o[2])
            else:
                o = cops[j - 1]
                cur[j], cops[j] = ins, (o[0], o[1], o[2] + 1)
        prev, ops = cur, cops
    return prev[m], ops[m]


def run(minutes, speed, seed, out):
    audio, ref_text, events = build(minutes, seed)
    t = Transcriber("swift", DEFAULTS["cpu_threads"], english=DEFAULTS["english_model"])
    updates = []  # (audio_time, wall_time, text)
    t0 = time.monotonic()
    pos = {"n": 0}

    def on_partial(text):
        updates.append((pos["n"] / RATE, time.monotonic() - t0, text))

    session = StreamingSession(t, on_partial=on_partial, hotwords=None)
    meter = LevelMeter()
    for i in range(0, len(audio), CHUNK):
        chunk, _ = meter.process(audio[i:i + CHUNK], time.monotonic())
        session.feed(chunk.astype(np.float32))
        pos["n"] = i + CHUNK
        delay = t0 + (i + CHUNK) / RATE / speed - time.monotonic()
        if delay > 0:
            time.sleep(delay)
    stop_at = time.monotonic()
    raw = session.finish()
    finish_secs = time.monotonic() - stop_at
    final = format_text(raw, DEFAULTS).text

    ref, hyp = words(ref_text), words(final)
    dist, (sub, dele, ins) = align(ref, hyp)

    # words that appeared while nobody was speaking (after the last sentence had 3 s to finish)
    silences = [(s + 3, e) for kind, s, e, _ in events if kind == "silence" and e - s > 5]
    halluc = []
    for k in range(1, len(updates)):
        at, _, text = updates[k]
        if any(s <= at <= e for s, e in silences):
            before, after = words(updates[k - 1][2]), words(text)
            if len(after) > len(before):
                halluc.append((round(at, 1), " ".join(after[len(before):])))

    # how much already-shown text got rewritten between updates (in words)
    depths, worst, big = [], None, []
    for k in range(1, len(updates)):
        a, b = words(updates[k - 1][2]), words(updates[k][2])
        common = 0
        for x, y in zip(a, b):
            if x != y:
                break
            common += 1
        depths.append(len(a) - common)
        if depths[-1] > 20:
            big.append((depths[-1], round(updates[k][0], 1), len(a), len(b),
                        " ".join(a[max(0, common - 3):common + 8]), " ".join(b[max(0, common - 3):common + 8])))
        if worst is None or depths[-1] > worst[0]:
            worst = (depths[-1], round(updates[k][0], 1), " ".join(a[max(0, common - 3):common + 12]),
                     " ".join(b[max(0, common - 3):common + 12]))

    # how long after a sentence ended until its last words showed up
    lags = []
    for kind, s, e, i in events:
        if kind != "speech":
            continue
        target = " ".join(words(json.loads((CACHE / "refs.json").read_text())[str(i)])[-3:])
        for at, wall, text in updates:
            if at >= e and target in " ".join(words(text)):
                lags.append(wall - e / speed)
                break

    report = {
        "minutes": minutes, "speed": speed, "seed": seed,
        "audio_seconds": round(len(audio) / RATE, 1),
        "sentences": sum(1 for e in events if e[0] == "speech"),
        "silent_gaps": len(silences),
        "ref_words": len(ref), "out_words": len(hyp),
        "wer_vs_clean": round(dist / max(1, len(ref)), 4),
        "substituted": sub, "missing": dele, "extra": ins,
        "words_invented_in_silence": sum(len(h[1].split()) for h in halluc),
        "invented_examples": halluc[:5],
        "live_updates": len(updates),
        "rewrite_words_mean": round(float(np.mean(depths)), 2) if depths else 0,
        "rewrite_words_p95": float(np.percentile(depths, 95)) if depths else 0,
        "rewrite_words_max": int(max(depths)) if depths else 0,
        "worst_rewrite": worst,
        "rewrites_over_20_words": big[:10],
        "frozen_sentences": session.commits,
        "text_lag_seconds_median": round(float(np.median(lags)), 2) if lags else None,
        "text_lag_seconds_p95": round(float(np.percentile(lags, 95)), 2) if lags else None,
        "finish_seconds_after_stop": round(finish_secs, 2),
        "peak_memory_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
        "final_text_start": final[:300],
        "final_text_end": final[-300:],
    }
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["prepare", "run"])
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="long-report.json")
    args = ap.parse_args()
    if args.cmd == "prepare":
        prepare()
    else:
        run(args.minutes, args.speed, args.seed, args.out)
