"""Which sentences should go to the English model? Today: the Hinglish model's text must
look English (is_english). A misheard English word ("Aakar isi" for "accuracy") then blocks
it. Here the English model's own confidence (avg log-prob) is tried as an extra signal,
on real Hindi (FLEURS), real code-mixed Hinglish (MUCS) and real Indian English (Svarah).
Caches per-clip results in reports/router_cache.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from faster_whisper import WhisperModel  # noqa: E402

from bolo.audio import load_wav  # noqa: E402
from bolo.config import DEFAULTS, MODELS_DIR  # noqa: E402
from bolo.engine import Transcriber, is_english, is_pure_hindi, join  # noqa: E402
from bolo.formatter import HINDI_HINTS, format_text  # noqa: E402
from realtest import align, load_clips, words_of  # noqa: E402

CACHE = Path(__file__).parent / "reports" / "router_cache.json"
cfg = {**DEFAULTS, "numbers_as_words": False}
rows = json.loads(CACHE.read_text()) if CACHE.exists() else {}


def compute(clips):
    """Offline results (Hinglish model, English model + confidence, Hindi re-do) for clips not cached yet."""
    todo = [c for c in clips if str(c[1]) not in rows]
    if not todo:
        return
    t = Transcriber("swift", 8, hindi="small-hindi")
    eng = WhisperModel(str(MODELS_DIR / "small.en"), device="cpu", compute_type="int8", cpu_threads=8)
    for i, (lang, path, ref) in enumerate(todo):
        if str(path) in rows:
            continue
        a = load_wav(path)
        swift = join(s[2] for s in t.transcribe(a, final=True))
        segs, _ = eng.transcribe(a, language="en", beam_size=4, condition_on_previous_text=False, vad_filter=True)
        segs = list(segs)
        en_text = " ".join(s.text.strip() for s in segs)
        n = sum(len(s.tokens) for s in segs) or 1
        en_lp = sum(s.avg_logprob * len(s.tokens) for s in segs) / n
        hindi = t._refine_hindi(a, swift) if (t.hindi is not None and is_pure_hindi(swift)) else swift
        rows[str(path)] = {"lang": lang, "ref": ref, "swift": swift, "en": en_text, "en_lp": en_lp, "hindi": hindi}
        if i % 20 == 0:
            CACHE.write_text(json.dumps(rows, ensure_ascii=False))
            print(f"{i}/{len(todo)}", flush=True)
    CACHE.write_text(json.dumps(rows, ensure_ascii=False))


def errors(ref, text):
    return sum(1 for o in align(ref, words_of(format_text(text, cfg).text)) if o[0] != "ok")


def route(r, thr, max_markers):
    """Shipped router plus: the English model is confident and its text is English."""
    if is_english(r["swift"]):
        return r["en"] or r["swift"]
    markers = sum(w in HINDI_HINTS for w in r["swift"].lower().split())
    if thr is not None and r["en_lp"] > thr and is_english(r["en"]) and markers <= max_markers:
        return r["en"]
    return r["hindi"]


def sample(n=None, seed=7):
    """A fixed sample of real clips per language (the same one for every comparison)."""
    import random
    n = n or {"hi": 40, "en": 40, "mix": 60}
    rng = random.Random(seed)
    clips = load_clips()
    out = []
    for lang, k in n.items():
        sel = sorted((c for c in clips if c[0] == lang), key=lambda c: str(c[1]))
        out += rng.sample(sel, min(k, len(sel)))
    return out


def score(thr, mm=1, paths=None):
    out = {}
    for lang in ("hi", "mix", "en"):
        sel = [r for p, r in rows.items() if r["lang"] == lang and (paths is None or p in paths)]
        e = sum(errors(r["ref"], route(r, thr, mm)) for r in sel)
        out[lang] = 100 * e / max(1, sum(len(r["ref"]) for r in sel))
    return out


if __name__ == "__main__":
    picked = sample()
    compute(picked)
    paths = {str(c[1]) for c in picked}
    base = score(None, paths=paths)
    print("shipped router          " + "  ".join(f"{k} {v:5.1f}%" for k, v in base.items()))
    for mm in (0, 1, 2):
        for thr in (-0.2, -0.3, -0.4, -0.5, -0.6, -0.8):
            s = score(thr, mm, paths)
            print(f"+ confident English > {thr:4.1f}, Hindi markers <= {mm}  " + "  ".join(f"{k} {v:5.1f}%" for k, v in s.items()))
