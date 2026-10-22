"""Online engine (Groq) vs offline, on real speech: FLEURS Hindi, Svarah Indian English,
MUCS code-mixed Hinglish. Needs a Groq key (~/.config/bolo/groq.key) and router_eval.py's
cache (offline results). Every Groq reply is cached in reports/cloud_cache.json, and requests
stay under the free tier's 20 per minute.

  python tests/long/cloud_eval.py [N_PER_LANGUAGE]
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bolo import cloud as C  # noqa: E402
from bolo.audio import load_wav  # noqa: E402
from bolo.config import DEFAULTS  # noqa: E402
from bolo.engine import online_text  # noqa: E402
from bolo.formatter import format_text  # noqa: E402
from realtest import align, words_of  # noqa: E402
from router_eval import compute, route, rows, sample  # noqa: E402  (offline results, shipped router)

N = {"hi": 40, "en": 40, "mix": 60}
if len(sys.argv) > 1:
    N = {k: int(sys.argv[1]) for k in N}
OUT = Path(__file__).parent / "reports" / "cloud_cache.json"
cache = json.loads(OUT.read_text()) if OUT.exists() else {}
cfg = {**DEFAULTS, "numbers_as_words": False}
cloud = C.Cloud()
assert cloud.key, "no Groq key: save one with  bolo key gsk_…"
last = [0.0]


def throttled(fn):
    """At most ~18 requests a minute (free tier: 20)."""
    def run(*a, **k):
        wait = 3.4 - (time.time() - last[0])
        if wait > 0:
            time.sleep(wait)
        last[0] = time.time()
        return fn(*a, **k)
    return run


cloud.transcribe = throttled(cloud.transcribe)
real_format = cloud.format
cloud.format = throttled(cloud.format)


def errors(ref, text):
    return sum(1 for o in align(ref, words_of(format_text(text or "", cfg).text)) if o[0] != "ok")


clips = sample({k: v for k, v in N.items()})
compute(clips)
picked = [str(x[1]) for x in clips]

for i, path in enumerate(picked):
    r = rows[path]
    c = cache.setdefault(path, {})
    a = None
    if "shipped" not in c:
        a = load_wav(path)
        c["shipped"] = online_text(cloud, a, r["swift"])
        c["err"] = cloud.last_error
    if "auto_raw" not in c:
        a = a if a is not None else load_wav(path)
        c["auto_raw"] = cloud.transcribe(a)          # Whisper picks the language itself
    if "auto" not in c and c["auto_raw"] is not None:
        raw = c["auto_raw"]
        c["auto"] = raw if not C.DEVANAGARI.search(raw) else cloud.format(raw, alt=r["swift"])
    if "small_llm" not in c and r["lang"] != "en":
        hi = cloud.transcribe(a if a is not None else load_wav(path), language="hi")
        c["hi_raw"] = hi
        c["small_llm"] = cloud.format(hi, alt=r["swift"], model="openai/gpt-oss-20b") if hi else None
        c["qwen"] = cloud.format(hi, alt=r["swift"], model="qwen/qwen3.8-27b") if hi else None
    if i % 10 == 0:
        OUT.write_text(json.dumps(cache, ensure_ascii=False, indent=0))
        print(f"{i}/{len(picked)}  {cloud.last_error or ''}", flush=True)
    if not cloud.available:
        # a network blip or the per-minute limit: wait it out (up to 5 minutes), then redo this clip
        print("waiting:", cloud.last_error, flush=True)
        end = time.time() + 300
        while not cloud.available and time.time() < end:
            time.sleep(5)
        for k in [k for k, v in c.items() if v is None]:
            del c[k]
        if not cloud.available:
            print("stopped:", cloud.last_error)
            break
OUT.write_text(json.dumps(cache, ensure_ascii=False, indent=0))

print(f"\n{'':34s}" + "".join(f"{k:>10s}" for k in ("Hindi", "English", "Hinglish")))
for label, key in (("offline (shipped)", None), ("online: per-chunk language + gpt-oss-120b", "shipped"),
                   ("online: Whisper auto language", "auto"), ("online: Hindi + gpt-oss-20b", "small_llm"),
                   ("online: Hindi + qwen3.8-27b", "qwen")):
    line = f"{label:34s}"
    for lang in ("hi", "en", "mix"):
        sel = [p for p in picked if rows[p]["lang"] == lang and p in cache]
        if key in ("small_llm", "qwen") and lang == "en":
            line += f"{'-':>10s}"
            continue
        e = tot = fails = 0
        for p in sel:
            r = rows[p]
            if key is None:
                text = route(r, None, 1)
            else:
                text = cache[p].get(key)
                if text is None:            # online failed: the app keeps the offline text
                    fails += 1
                    text = route(r, None, 1)
            e += errors(r["ref"], text)
            tot += len(r["ref"])
        line += f"{100 * e / max(1, tot):9.1f}%" + ("" if not fails else f"({fails}f)")
    print(line)
