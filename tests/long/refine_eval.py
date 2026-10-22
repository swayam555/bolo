"""Before/after for the background re-do: Hinglish model + English model, with and
without the Hindi model, on 85 noisy real recordings (FLEURS Hindi + Svarah English)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import options_eval as oe  # noqa: E402  (builds the same noisy data set)
from bolo.engine import join, is_pure_hindi  # noqa: E402

t = oe.t
t.set_hindi("small-hindi")
switched = {"n": 0}


def with_hindi(a, prev):
    text = join(s[2] for s in t.transcribe(a, final=True))
    if is_pure_hindi(text):
        switched["n"] += 1
    return t.refine(a, text)


t0 = time.time()
oe.score("Hinglish + English + Hindi models", with_hindi)
print(f"pure-Hindi sentences re-done: {switched['n']} of 60, {(time.time() - t0) / 85:.2f}s per clip overall")
