"""Hybrid check: Hinglish model for everything, English model re-does sentences
that are clearly English. Measured on Indian-accented English (Svarah) and on
the Hindi/English long-test script (where Hindi sentences must stay untouched).

  python tests/long/hybrid_eval.py small.en
"""
import glob
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from faster_whisper import WhisperModel  # noqa: E402

from accent_eval import DATA, SNAP, norm  # noqa: E402
from bolo.audio import load_wav  # noqa: E402
from bolo.engine import Transcriber, is_english  # noqa: E402
from longtest import CACHE, align, sentences  # noqa: E402

eng_name = sys.argv[1] if len(sys.argv) > 1 else "small.en"
swift = Transcriber("swift", 8)
eng = WhisperModel(eng_name, device="cpu", compute_type="int8", cpu_threads=8, download_root=str(SNAP))


def english(audio):
    segs, _ = eng.transcribe(audio, language="en", beam_size=4, condition_on_previous_text=False, vad_filter=True)
    return " ".join(s.text.strip() for s in segs)


# 1) Indian-accented English
errs_s = errs_h = total = switched = 0
t_extra = 0.0
clips = sorted(glob.glob(str(DATA / "svarah" / "*.wav")))
for c in clips:
    ref = norm(Path(c[:-4] + ".txt").read_text().strip().split("\t")[-1])
    a = load_wav(c)
    s = " ".join(x[2] for x in swift.transcribe(a, final=True))
    h = s
    if is_english(s):
        t = time.time()
        h = english(a) or s
        t_extra += time.time() - t
        switched += 1
    errs_s += align(ref, norm(s))[0]
    errs_h += align(ref, norm(h))[0]
    total += len(ref)
print(f"Indian English ({len(clips)} clips): Hinglish model {100 * errs_s / total:.1f}% -> hybrid "
      f"{100 * errs_h / total:.1f}%  ({switched} sentences re-done, +{t_extra / max(1, switched):.2f}s each)")

# 2) Hindi / English script: which sentences get switched?
refs = json.loads((CACHE / "refs.json").read_text())
wrong = []
for i, (lang, text) in enumerate(sentences()):
    if is_english(refs[str(i)]) != (lang == "en"):
        wrong.append((lang, refs[str(i)]))
print(f"Script: {len(wrong)} of {len(refs)} sentences classified wrongly")
for w in wrong:
    print("   ", w)
