"""Optional online engine: Whisper large-v3 on Groq's free tier, plus a small LLM pass
that writes the result as Hinglish (Hindi in Roman letters, English as English).

Like Wispr Flow's pipeline (cloud ASR, then an LLM format step that is told the detected
language and the text before it). Only the standard library is used. Every failure
(no key, no internet, free limit reached, odd output) returns None, and the caller keeps
the offline text.
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
import wave

import numpy as np

from .config import CONFIG_DIR

API = os.environ.get("BOLO_GROQ_API", "https://api.groq.com/openai/v1")   # tests point this at a fake server
ASR_MODEL = "whisper-large-v3"
# On Groq's free plan (console.groq.com/docs/rate-limits, checked 2026-10-21): 30 requests/min,
# 1,000/day. The Llama models are no longer on the free plan.
LLM_MODEL = "openai/gpt-oss-120b"
KEY_FILE = CONFIG_DIR / "groq.key"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

FORMAT_PROMPT = """You turn speech-recognition output into the way an Indian person types in chat.
- Hindi words are written in Roman letters, with common chat spelling (kya, nahi, hai, kar rahe ho, mujhe, chahiye).
- English words keep normal English spelling (meeting, problem, download, accurate).
- Never translate. Hindi stays Hindi, English stays English, and the word order stays the same.
- Never answer, summarise, shorten or add anything: the output is the same words the speaker said.
- Fix a word only when the two transcripts together make the right word obvious.
- Add normal punctuation and capitalisation.
Reply with the text only."""


def load_key():
    key = os.environ.get("BOLO_GROQ_KEY", "").strip()
    if not key:
        try:
            key = KEY_FILE.read_text().strip()
        except OSError:
            key = ""
    return key or None


def save_key(key):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    key = (key or "").strip()
    if not key:
        KEY_FILE.unlink(missing_ok=True)
        return
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key + "\n")


def wav_bytes(audio, rate=16000):
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


class Cloud:
    name = "Groq"

    def __init__(self, key=None, timeout=15):
        self.key = key or load_key()
        self.timeout = timeout
        self.blocked_until = 0.0     # after "free limit reached" (429) or an auth error
        self.last_error = None
        self.calls = 0

    @property
    def base(self):
        return API

    def auth(self):
        return {"Authorization": f"Bearer {self.key}"}

    @property
    def available(self):
        return bool(self.key) and time.time() >= self.blocked_until

    def _request(self, path, body, content_type):
        req = urllib.request.Request(self.base + path, data=body, method="POST", headers={
            **self.auth(), "Content-Type": content_type, "User-Agent": "bolo-dictation"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                self.calls += 1
                data = json.loads(r.read())
                self.last_error = None
                return data
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode(errors="replace")
            if e.code == 429:
                wait = float(e.headers.get("retry-after") or 60)
                self.blocked_until = time.time() + min(wait, 3600)
                self.last_error = "free limit reached; using offline for now"
            elif e.code in (401, 403):
                self.blocked_until = time.time() + 3600
                self.last_error = f"the {self.name} key was refused"
            else:
                self.last_error = f"HTTP {e.code}: {detail}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self.blocked_until = time.time() + 20   # offline: retry a little later
            self.last_error = f"no connection ({e})"
        except ValueError as e:
            self.last_error = f"bad reply ({e})"
        return None

    def transcribe(self, audio, language=None, prompt=None):
        """Raw Whisper large-v3 text, or None."""
        if not self.available:
            return None
        fields = {"model": ASR_MODEL, "response_format": "verbose_json", "temperature": "0"}
        if language:
            fields["language"] = language
        if prompt:
            fields["prompt"] = prompt[:800]
        b = uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                     f'Content-Type: audio/wav\r\n\r\n'.encode() + wav_bytes(audio) + b"\r\n")
        parts.append(f"--{b}--\r\n".encode())
        r = self._request("/audio/transcriptions", b"".join(parts), f"multipart/form-data; boundary={b}")
        if not r:
            return None
        # drop segments Whisper itself thinks are not speech (its silence hallucinations)
        segs = r.get("segments") or []
        if segs:
            keep = [s["text"] for s in segs
                    if not (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -0.8)]
            return " ".join(t.strip() for t in keep).strip()
        return (r.get("text") or "").strip()

    def format(self, text, alt=None, previous=None, words=None, language="hi", model=LLM_MODEL):
        """Hinglish version of `text` (one recogniser) using `alt` (a second one) as a hint."""
        if not self.available or not text:
            return None
        user = []
        if previous:
            user.append(f"Text just before (context only, do not repeat): {previous[-300:]}")
        if words:
            user.append(f"Names and words the speaker uses: {', '.join(words)[:400]}")
        user.append(f"Detected language: {'Hindi/Hinglish' if language == 'hi' else 'English'}")
        user.append(f"Transcript A (more accurate words, may be in Devanagari): {text}")
        if alt:
            user.append(f"Transcript B (already in Roman letters, less accurate): {alt}")
        req = {"model": model, "temperature": 0, "max_tokens": 2048, "messages": [
            {"role": "system", "content": FORMAT_PROMPT},
            {"role": "user", "content": "\n".join(user)}]}
        if model.startswith("openai/gpt-oss"):
            # reasoning models: keep the thinking short and out of the reply
            req.update(reasoning_effort="low", include_reasoning=False)
        body = json.dumps(req).encode()
        r = self._request("/chat/completions", body, "application/json")
        if not r:
            return None
        try:
            out = r["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, AttributeError):
            return None
        out = out.strip().strip("\"").strip()
        return out if plausible(text, out) else None


def plausible(source, out):
    """The LLM must return a transcript of the same speech, not an answer or a summary."""
    out = out.strip().strip('"').strip()
    if not out or DEVANAGARI.search(out) or "\n\n" in out:
        return False
    n, m = len(source.split()), len(out.split())
    return 0.6 * n - 1 <= m <= 1.5 * n + 2



GEMINI_API = os.environ.get("BOLO_GEMINI_API", "https://generativelanguage.googleapis.com/v1beta")
# Tried in order; a model Google retires answers 404 and the next one is used.
GEMINI_MODELS = ["gemini-3.5-transcribe", "gemini-3.5-flash", "gemini-3.8-flash"]
GEMINI_KEY_FILE = CONFIG_DIR / "gemini.key"
GEMINI_PROMPT = (
    "Transcribe this speech exactly as spoken, word for word. The speaker mixes Hindi and English (Hinglish). "
    "Write Hindi words in Roman letters using simple chat spelling (kya, nahi, hai, mujhe, chahiye) and English "
    "words in normal English spelling. Never translate, summarise, answer or add anything. Add normal "
    "punctuation. Output only the transcript. If there is no speech, output nothing.")


def load_gemini_key():
    key = os.environ.get("BOLO_GEMINI_KEY", "").strip()
    if not key:
        try:
            key = GEMINI_KEY_FILE.read_text().strip()
        except OSError:
            key = ""
    return key or None


def save_gemini_key(key):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    key = (key or "").strip()
    if not key:
        GEMINI_KEY_FILE.unlink(missing_ok=True)
        return
    fd = os.open(GEMINI_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key + "\n")


class Gemini(Cloud):
    """Google Gemini free tier. One request turns the audio straight into Roman-letter Hinglish
    (no separate formatting step). Google says it may use free-tier content to improve its
    products, so the Settings page warns about it and Groq stays the default."""
    name = "Google"
    group_s = 50.0       # seconds of speech per request: the free tier allows only 3 requests a minute per model

    @property
    def base(self):
        return GEMINI_API

    def __init__(self, key=None, timeout=30):
        super().__init__(key or load_gemini_key(), timeout)
        self.model = GEMINI_MODELS[0]
        self.model_blocked = {}          # model -> time its per-minute limit ends (limits are per model)

    def auth(self):
        return {"x-goog-api-key": self.key}

    def direct(self, audio, words=None, previous=None):
        """Finished Hinglish text for `audio`, or None."""
        if not self.available or audio is None:
            return None
        import base64
        text = GEMINI_PROMPT
        if words:
            text += f" Names and words the speaker may use: {', '.join(words)[:400]}."
        if previous:
            text += f" The text just before this clip (context only, do not repeat it): {previous[-200:]}"
        body = json.dumps({"contents": [{"parts": [
            {"text": text},
            {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(wav_bytes(audio)).decode()}}]}],
            "generationConfig": {"temperature": 0}}).encode()
        r = None
        for model in GEMINI_MODELS[GEMINI_MODELS.index(self.model):] + GEMINI_MODELS[:GEMINI_MODELS.index(self.model)]:
            if self.model_blocked.get(model, 0) > time.time():
                continue
            r = self._request(f"/models/{model}:generateContent", body, "application/json")
            if r is not None:
                self.model = model
                break
            if self.last_error and self.last_error.startswith("HTTP 404"):
                self.last_error = None       # model retired: try the next one
                continue
            if self.last_error and self.last_error.startswith("free limit"):
                # this model's per-minute limit: another model has its own
                self.model_blocked[model] = self.blocked_until
                self.blocked_until = 0.0
                continue
            break
        else:
            live = [t for t in self.model_blocked.values() if t > time.time()]
            if live:
                self.blocked_until = min(live)
                self.last_error = "free limit reached; using offline for now"
        if not r:
            return None
        try:
            parts = r["candidates"][0]["content"]["parts"]
            out = "".join(p.get("text", "") for p in parts).strip()
        except (KeyError, IndexError, TypeError):
            return None
        out = out.strip('"').strip()
        return out or None
