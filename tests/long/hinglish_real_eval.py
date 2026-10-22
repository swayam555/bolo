"""Real code-mixed Hinglish (OpenSLR-104 / MUCS 2021, 150 recordings): Hinglish model
alone vs the shipped pipeline (plus English and Hindi re-checks). Skeleton compare."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bolo.audio import load_wav  # noqa: E402
from bolo.config import DEFAULTS  # noqa: E402
from bolo.engine import Transcriber, join  # noqa: E402
from bolo.formatter import format_text  # noqa: E402
from realtest import DATA, align, words_of  # noqa: E402

t = Transcriber("swift", 8, english="small.en", hindi="small-hindi")
cfg = {**DEFAULTS, "numbers_as_words": False}
err = {"Hinglish model only": 0, "Bolo (shipped)": 0}
total, t0 = 0, time.time()
examples = []
for line in (DATA / "mucs" / "clips" / "refs.tsv").read_text(encoding="utf-8").splitlines():
    uid, ref_text = line.split("\t", 1)
    a = load_wav(DATA / "mucs" / "clips" / f"{uid}.wav")
    ref = words_of(ref_text, devanagari=True)
    swift = join(s[2] for s in t.transcribe(a, final=True))
    shipped = t.refine(a, swift)
    total += len(ref)
    for k, txt in (("Hinglish model only", swift), ("Bolo (shipped)", shipped)):
        err[k] += sum(1 for o in align(ref, words_of(format_text(txt, cfg).text)) if o[0] != "ok")
    if len(examples) < 8:
        examples.append((ref_text, format_text(shipped, DEFAULTS).text))
for k, v in err.items():
    print(f"{k:22s} {100 * v / total:5.1f}% wrong words")
print(f"{(time.time() - t0) / 150:.2f}s per recording\n")
for r, h in examples:
    print("said :", r, "\nbolo :", h, "\n")
