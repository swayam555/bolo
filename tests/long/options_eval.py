"""Which decoding options help on real speech? Per-recording word error rate
(consonant-skeleton compare) for FLEURS Hindi + Svarah English, with room noise
and quiet levels like a laptop mic."""
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bolo.audio import load_wav  # noqa: E402
from bolo.engine import Transcriber, join  # noqa: E402
from realtest import align, load_clips, room_noise, words_of  # noqa: E402

r = random.Random(5)
clips = load_clips()
hi = r.sample([c for c in clips if c[0] == "hi"], 60)
en = r.sample([c for c in clips if c[0] == "en"], 25)
rng = np.random.default_rng(5)
data = []
for lang, path, ref in hi + en:
    a = load_wav(path) * r.uniform(0.35, 1.0)
    data.append((lang, a + room_noise(len(a), rng), ref))

t = Transcriber("swift", 8, english="small.en")


def score(name, fn):
    errs = {"hi": [0, 0], "en": [0, 0]}
    prev = None
    for lang, a, ref in data:
        text = fn(a, prev)
        prev = text
        ops = align(ref, words_of(text))
        errs[lang][0] += sum(1 for o in ops if o[0] != "ok")
        errs[lang][1] += len(ref)
    print(f"{name:34s} Hindi {100 * errs['hi'][0] / errs['hi'][1]:5.1f}%   "
          f"English {100 * errs['en'][0] / errs['en'][1]:5.1f}%", flush=True)


def base(a, prev):
    text = join(s[2] for s in t.transcribe(a, final=True))
    return t.refine(a, text)


def normalized(a, prev):
    a = a - a.mean()
    peak = np.percentile(np.abs(a), 99.5)
    if peak > 1e-4:
        a = a * min(8.0, 0.5 / peak)
    return base(a, prev)


def wide_beam(a, prev):
    segs, _ = t.model.transcribe(a, language="en", beam_size=6, temperature=[0.0, 0.2, 0.4],
                                 condition_on_previous_text=False, vad_filter=True)
    return t.refine(a, " ".join(s.text.strip() for s in segs))


def with_context(a, prev):
    text = join(s[2] for s in t.transcribe(a, final=True, hotwords=prev or None))
    return t.refine(a, text)


if __name__ == "__main__":
    score("current", base)
    score("loudness normalised", normalized)
    score("wider beam (6)", wide_beam)
    score("previous sentence as context", with_context)
