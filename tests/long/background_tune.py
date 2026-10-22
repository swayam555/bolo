"""Tune the background-voice filter: over a real-speech session, how much of the
real speakers' speech would be muted (should be ~0) and is the known background
voice (FLEURS 4562605911728490657.wav, 12-17.8 s into the clip) muted?"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bolo.audio import RATE  # noqa: E402
from bolo.engine import speech_regions  # noqa: E402
from realtest import build  # noqa: E402

audio, events = build(10, 21)
audio = audio - 0.126
regions = []
for kind, a, b, info in events:
    if kind != "speech":
        continue
    seg = audio[int(a * RATE):int(b * RATE)]
    for s, e in speech_regions(seg):
        bg = info["file"] == "4562605911728490657.wav" and s / RATE > 11
        regions.append((seg[s:e], bg, (e - s) / RATE))


def mean_rms(x):
    return float(np.sqrt(np.mean(x * x)))


def p90(x):
    f = 320
    n = len(x) // f
    if n == 0:
        return mean_rms(x)
    fr = np.sqrt((x[:n * f].reshape(n, f) ** 2).mean(axis=1))
    return float(np.percentile(fr, 90))


RATIOS = (0.25,)
VAR = 6


def simulate(regions, label):
  print(label)
  for name, metric in (("90th pct frames", p90),):
    for ratio in RATIOS:
        levels, muted_real, real, bg_muted = [], 0.0, 0.0, None
        for seg, bg, dur in regions:
            lv = metric(seg)
            ref = float(np.median(levels[-30:])) if len(levels) >= 3 else lv
            mute = lv < ratio * ref
            if bg:
                bg_muted = mute
            else:
                real += dur
                muted_real += dur if mute else 0
                if not mute:
                    levels.append(lv)
        print(f"  {name:16s} ratio {ratio:.2f}: real speech muted {100 * muted_real / real:5.1f}%   "
              f"background voice muted: {bg_muted}")


simulate(regions, "many speakers at different volumes (as built):")
# one speaker at one mic: every recording levelled to the same loudness, +-3 dB
rng = np.random.default_rng(1)
level_by_clip, one = {}, []
for kind, a, b, info in events:
    if kind != "speech":
        continue
    seg = audio[int(a * RATE):int(b * RATE)]
    regs = speech_regions(seg)
    if not regs:
        continue
    main = [seg[s:e] for s, e in regs if not (info["file"] == "4562605911728490657.wav" and s / RATE > 11)]
    g = 0.05 / max(1e-4, p90(np.concatenate(main))) * 10 ** (rng.uniform(-VAR, VAR) / 20)
    for s, e in regs:
        bg = info["file"] == "4562605911728490657.wav" and s / RATE > 11
        one.append((seg[s:e] * g, bg, (e - s) / RATE))
simulate(one, f"one speaker at one mic (levelled, +-{VAR} dB):")
