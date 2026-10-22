"""Side by side: Swift's Hinglish vs Collabora Hindi + romanisation, on real FLEURS speech."""
import glob
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from faster_whisper import WhisperModel  # noqa: E402

from bolo.audio import load_wav  # noqa: E402
from bolo.engine import Transcriber, join  # noqa: E402
from bolo.romanize import romanize  # noqa: E402
from realtest import load_clips  # noqa: E402

r = random.Random(11)
clips = r.sample([c for c in load_clips() if c[0] == "hi"], 6)
swift = Transcriber("swift", 8)
small = WhisperModel(glob.glob(str(Path.home() / ".cache/bolo-accent/models/models--collabora--faster-whisper-small-hindi/snapshots/*"))[0],
                     device="cpu", compute_type="int8", cpu_threads=8)
tsv = {l.split("\t")[1]: l.split("\t")[2] for l in (Path.home() / ".cache/bolo-accent/fleurs/dev.tsv").read_text().splitlines()}
for _, p, _ in clips:
    a = load_wav(p)
    dev = " ".join(s.text for s in small.transcribe(a, language="hi", beam_size=4, vad_filter=True)[0])
    print("truth :", romanize(tsv[p.name]))
    print("swift :", join(s[2] for s in swift.transcribe(a, final=True)))
    print("small :", romanize(dev))
    print()
