"""Speech models: where they come from, and a verified download.

Every file is pinned to a repository revision and checked against the SHA-256 of a copy
that was tested with Bolo, so a changed upload is refused instead of being run.
"""
import hashlib
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import MODELS_DIR

HF = os.environ.get("BOLO_MODEL_URL", "https://huggingface.co/{repo}/resolve/{rev}/{file}")

CATALOG = {
    # Oriserve/Whisper-Hindi2Hinglish-Swift (Apache-2.0) as CTranslate2 int8. This copy is
    # byte-identical to one converted locally from Oriserve's weights with ct2-transformers-converter.
    "swift": {
        "repo": "MSpider3/whisper-hindi2hinglish-swift-ct2", "rev": "484362f23d657c07c2762ce1c52d7b4a7ab49d25",
        "about": "Hinglish speech model (Oriserve Swift, Apache-2.0)",
        "files": {
            "config.json": "7dcc85f06f98312a1146df7f28959c358c87ab3d01c369eacd4b22f1ec2c43e4",
            "model.bin": "223a6e80ea056a01a7bf748a44e7a1c11ab79601ce5f84720365aac38565b87f",
            "preprocessor_config.json": "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d",
            "tokenizer.json": "7e146198186d5e3b9ce7d9d7f131b69b44569eaed9ad64a5516629a6c6a865c4",
            "vocabulary.json": "22f3cb2fc2be1545b9a7db8e993ddd59aeccadfbc7d7b00ca517ca8960864766",
        }, "mb": 78, "bytes": 81398368},
    "small.en": {
        "repo": "Systran/faster-whisper-small.en", "rev": "d1d751a5f8271d482d14ca55d9e2deeebbae577f",
        "about": "English model for Indian-accented English (OpenAI Whisper small.en, MIT)",
        "files": {
            "config.json": "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae",
            "model.bin": "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a",
            "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
            "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
        }, "mb": 464, "bytes": 486098798},
    "base.en": {
        "repo": "Systran/faster-whisper-base.en", "rev": "3d3d5dee26484f91867d81cb899cfcf72b96be6c",
        "about": "Faster English model (OpenAI Whisper base.en, MIT)",
        "files": {
            "config.json": "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb",
            "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
            "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
            "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
        }, "mb": 141, "bytes": 147769510},
    "small-hindi": {
        "repo": "collabora/faster-whisper-small-hindi", "rev": "92e09a8982af971cf2033ed592d4ef8b249baad2",
        "about": "Hindi model that re-checks pure Hindi sentences (Collabora, CC-BY-4.0)",
        "files": {
            "config.json": "a009751ea519c21514a766f08b33784c0ce0aef4f3fafdc3687f56e33ef35b1a",
            "model.bin": "0ad00358a5dd71fc8e094a768caa1f67dad9dbb107641cc6323502a0bf7c2ef7",
            "preprocessor_config.json": "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d",
            "tokenizer.json": "27fc476bfe7f17299480be2273fc0608e4d5a99aba2ab5dec5374b4482d1a566",
            "vocabulary.json": "5ad28279db5e546349708b9a74736e2c018737ac5a600f1048f1f26c99b85b47",
        }, "mb": 465, "bytes": 487097397},
    # Read-aloud offline voice: Kokoro-82M (Apache-2.0), int8 ONNX from the kokoro-onnx project.
    "kokoro": {
        "url": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{file}",
        "about": "Offline read-aloud voice (Kokoro-82M, Apache-2.0)",
        "files": {
            "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
            "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
        }, "mb": 115, "bytes": 120575669},
}

# "standard": best offline accuracy. "lite": the Hinglish model only, for people who use
# the online engine (or have little disk/RAM); English/Hindi re-checks are then off.
PLANS = {"standard": ["swift", "small.en", "small-hindi"], "lite": ["swift"], "voice": ["kokoro"]}


def installed(name, models_dir=None):
    d = Path(models_dir or MODELS_DIR) / name
    return all((d / f).exists() for f in CATALOG[name]["files"])


def missing(plan="standard", models_dir=None):
    return [n for n in PLANS[plan] if not installed(n, models_dir)]


def download(name, progress=None, models_dir=None, base=HF):
    """Downloads one model into MODELS_DIR/name. progress(done_bytes, total_bytes)."""
    spec = CATALOG[name]
    dest = Path(models_dir or MODELS_DIR) / name
    tmp = dest.with_name(name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    total, done = spec["bytes"], 0
    try:
        for fname, sha in spec["files"].items():
            tmpl = spec["url"] if "url" in spec and base == HF else base
            url = tmpl.format(repo=spec.get("repo", name), rev=spec.get("rev", ""), file=fname)
            for attempt in range(4):        # networks hiccup (DNS, Wi-Fi): retry before giving up
                h, got = hashlib.sha256(), 0
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "bolo-dictation"})
                    with urllib.request.urlopen(req, timeout=60) as r, open(tmp / fname, "wb") as out:
                        while chunk := r.read(1 << 20):
                            out.write(chunk)
                            h.update(chunk)
                            got += len(chunk)
                            if progress:
                                progress(min(done + got, total), total)
                    break
                except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                    if attempt == 3 or (isinstance(e, urllib.error.HTTPError) and e.code < 500):
                        raise
                    time.sleep(5 * (attempt + 1))
            done += got
            if h.hexdigest() != sha:
                raise ValueError(f"{name}/{fname}: checksum mismatch (the download was changed or damaged)")
        shutil.rmtree(dest, ignore_errors=True)
        tmp.rename(dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dest


def setup_cli(plan="standard"):
    """`bolo setup [--lite]`: downloads what is missing, with a text progress bar."""
    todo = missing(plan)
    if not todo:
        print("All speech models are installed.")
        return 0
    for name in todo:
        spec = CATALOG[name]
        print(f"Downloading {spec['about']} (~{spec['mb']} MB)")

        def bar(done, total):
            n = int(30 * done / total)
            sys.stdout.write(f"\r  [{'#' * n}{'.' * (30 - n)}] {done / 1048576:5.0f} / {total / 1048576:.0f} MB")
            sys.stdout.flush()
        try:
            download(name, bar)
        except Exception as e:
            print(f"\n  failed: {e}")
            return 1
        print("  ✓ verified")
    return 0
