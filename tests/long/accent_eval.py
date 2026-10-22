"""Indian-accented English: word error rate and speed of candidate models on
Svarah (AI4Bharat, CC-BY-4.0) recordings of real Indian speakers.

  python tests/long/accent_eval.py [model ...]
"""
import glob
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from faster_whisper import WhisperModel  # noqa: E402

from bolo.audio import load_wav  # noqa: E402
from bolo.config import MODELS_DIR  # noqa: E402
from longtest import align  # noqa: E402

DATA = Path.home() / ".cache" / "bolo-accent"
SNAP = DATA / "models"
MODELS = {
    "swift (current)": str(MODELS_DIR / "swift"),
    "base.en": "base.en",
    "distil-small.en": "distil-small.en",
    "small.en": "small.en",
}
NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
       "7": "seven", "8": "eight", "9": "nine", "10": "ten"}


def norm(text):
    text = text.lower().replace("&", " and ").replace("+", " plus ")
    words = re.findall(r"[a-z0-9']+", text)
    return [NUM.get(w, w).replace("'", "") for w in words]


def main(names):
    clips = sorted(glob.glob(str(DATA / "svarah" / "*.wav")))
    refs = {}
    for c in clips:
        line = Path(c[:-4] + ".txt").read_text().strip()
        refs[c] = line.split("\t")[-1]
    secs = sum(len(load_wav(c)) for c in clips) / 16000
    print(f"{len(clips)} clips, {secs / 60:.1f} min of Indian-accented English\n")
    for name in names:
        m = WhisperModel(MODELS[name], device="cpu", compute_type="int8", cpu_threads=8,
                         download_root=str(SNAP))
        errs = total = 0
        t0 = time.time()
        worst = []
        for c in clips:
            segs, _ = m.transcribe(load_wav(c), language="en", beam_size=4, condition_on_previous_text=False,
                                   vad_filter=True)
            hyp = " ".join(s.text for s in segs)
            r, h = norm(refs[c]), norm(hyp)
            d, _ = align(r, h)
            errs += d
            total += len(r)
            worst.append((d / max(1, len(r)), refs[c], hyp.strip()))
        dt = time.time() - t0
        print(f"{name:18s} WER {100 * errs / total:5.1f}%   {dt / len(clips):.2f}s per clip   "
              f"({dt / secs:.2f}x real time)")
        for w in sorted(worst, reverse=True)[:3]:
            print(f"    ref: {w[1][:90]}\n    got: {w[2][:90]}")


if __name__ == "__main__":
    main(sys.argv[1:] or list(MODELS))
