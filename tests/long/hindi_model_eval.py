"""Hindi accuracy: Hinglish Swift (Roman output) vs Collabora whisper-small-hindi
(Devanagari output), same 60 FLEURS recordings with room noise, skeleton compare."""
import glob
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from faster_whisper import WhisperModel  # noqa: E402

from bolo.audio import load_wav  # noqa: E402
from bolo.engine import Transcriber, join  # noqa: E402
from realtest import align, load_clips, room_noise, words_of  # noqa: E402

r = random.Random(5)
hi = r.sample([c for c in load_clips() if c[0] == "hi"], 60)
rng = np.random.default_rng(5)
data = [(load_wav(p) * r.uniform(0.35, 1.0), ref) for _, p, ref in hi]
data = [(a + room_noise(len(a), rng), ref) for a, ref in data]

swift = Transcriber("swift", 8)
small = WhisperModel(glob.glob(str(Path.home() / ".cache/bolo-accent/models/models--collabora--faster-whisper-small-hindi/snapshots/*"))[0],
                     device="cpu", compute_type="int8", cpu_threads=8)


def run(name, fn, devanagari):
    errs = total = 0
    t = time.time()
    for a, ref in data:
        ops = align(ref, words_of(fn(a), devanagari=devanagari))
        errs += sum(1 for o in ops if o[0] != "ok")
        total += len(ref)
    print(f"{name:28s} Hindi {100 * errs / total:5.1f}%   {(time.time() - t) / len(data):.2f}s per clip", flush=True)


run("Swift (Hinglish, base)", lambda a: join(s[2] for s in swift.transcribe(a, final=True)), False)
run("Collabora small-hindi", lambda a: " ".join(s.text for s in small.transcribe(
    a, language="hi", beam_size=4, vad_filter=True, condition_on_previous_text=False)[0]), True)
