"""Find where a hallucinated phrase comes from: replay the session timeline around a
given second and transcribe each speech clip / pause there with each model."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bolo.audio import RATE  # noqa: E402
from bolo.engine import Transcriber, join, speech_regions  # noqa: E402
from realtest import build  # noqa: E402

minutes, seed, lo, hi_ = float(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
audio, events = build(minutes, seed)
audio = audio - 0.126
t = Transcriber("swift", 8, english="small.en", hindi="small-hindi")
for kind, a, b, info in events:
    if b < lo or a > hi_:
        continue
    seg = audio[int(a * RATE):int(b * RATE)]
    regions = speech_regions(seg)
    sw = join(s[2] for s in t.transcribe(seg, final=True))
    print(f"{a:6.1f}-{b:6.1f} {kind:8s} vad={[(round(x/RATE,1), round(y/RATE,1)) for x, y in regions]}")
    if info and kind == "speech":
        print("   ref   :", " ".join(info["ref"])[:140])
    print("   swift :", sw)
    if sw:
        print("   refine:", t.refine(seg, sw))
