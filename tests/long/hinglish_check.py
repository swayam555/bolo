"""Does the Hindi re-do hurt code-mixed Hinglish? Prints every script sentence the
re-do changes, next to the Hinglish model's version and the script text."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bolo.audio import load_wav  # noqa: E402
from bolo.config import DEFAULTS  # noqa: E402
from bolo.engine import Transcriber, join  # noqa: E402
from bolo.formatter import format_text  # noqa: E402
from longtest import CACHE, sentences  # noqa: E402
from realtest import align, words_of  # noqa: E402

t = Transcriber("swift", 8, hindi="small-hindi")
changed = 0
err = {"hinglish": 0, "re-done": 0}
total = 0
for i, (lang, script) in enumerate(sentences()):
    if lang != "hi":
        continue
    a = load_wav(CACHE / f"{i:03d}.wav")
    swift = join(s[2] for s in t.transcribe(a, final=True))
    re_done = t.refine(a, swift)
    f1, f2 = format_text(swift, DEFAULTS).text, format_text(re_done, DEFAULTS).text
    ref = words_of(script, devanagari=True)
    total += len(ref)
    for k, txt in (("hinglish", f1), ("re-done", f2)):
        err[k] += sum(1 for o in align(ref, words_of(txt)) if o[0] != "ok")
    if f1 != f2:
        changed += 1
        print(f"script : {script}\nhinglish: {f1}\nre-done : {f2}\n")
print(f"{changed} sentences changed")
print(f"vs the script: Hinglish model {100 * err['hinglish'] / total:.1f}% wrong words, "
      f"with Hindi re-do {100 * err['re-done'] / total:.1f}%")
