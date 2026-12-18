"""User settings, stored as JSON in ~/.config/bolo/config.json."""
import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("BOLO_CONFIG_DIR", Path.home() / ".config" / "bolo"))
DATA_DIR = Path(os.environ.get("BOLO_DATA_DIR", Path.home() / ".local" / "share" / "bolo"))
CONFIG_FILE = CONFIG_DIR / "config.json"
DB_FILE = DATA_DIR / "bolo.db"
MODELS_DIR = Path(os.environ.get("BOLO_MODELS_DIR", Path.home() / ".local" / "share" / "bolo" / "models"))


def socket_path():
    run = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/bolo-{os.getuid()}"
    return os.environ.get("BOLO_SOCKET", os.path.join(run, "bolo.sock"))


DEFAULTS = {
    # Online engine: Whisper large-v3 + an LLM on Groq's free tier, when a key is saved
    # (Settings, or ~/.config/bolo/groq.key). On real recordings ~10% fewer wrong words for Hindi/Hinglish; uses less CPU; falls back to offline.
    "online": True,
    # Which online engine: "groq" (Whisper large-v3 + LLM) or "gemini" (Google free tier: Google may
    # use free-tier audio to improve its products, so it is opt-in).
    "online_engine": "groq",
    # Speech model: "swift" (whisper-base Hinglish fine-tune, fast on CPU).
    "model": "swift",
    # Re-does clearly English sentences with an English model: much better on Indian-accented
    # English (Svarah test: 17.5% → 12.6% wrong words). "small.en" (best), "base.en" (faster), "" (off)
    "english_model": "small.en",
    # Re-does pure-Hindi sentences with Collabora whisper-small-hindi (real Hindi speech test:
    # 33.9% → 24.0% wrong words), converted to Roman letters. "" = off
    "hindi_model": "small-hindi",
    "cpu_threads": max(2, min(8, (os.cpu_count() or 4) // 2)),
    # Style, like Wispr Flow's styles: formal | casual | very_casual
    "style": "casual",
    "hide_in_screenshots": True,  # Bolo's button and windows are left out of screenshots (see shot.py)
    "builtin_terms": True,        # tech/brand spelling pack (GitHub, WhatsApp, UPI...) in vocab.py
    # Rewrite scholarly romanisation (mainne, kyonki, nahin) into chat spelling (maine, kyunki, nahi).
    "casual_spelling": True,
    "remove_fillers": True,
    # Small numbers back to words: "bank ke liye 2" → "bank ke liye do", "say 1" → "say one"
    "numbers_as_words": True,
    "voice_commands": True,          # "new line", "new paragraph", "scratch that", "press enter"
    # type: keystrokes (works in terminals too); paste: clipboard + Ctrl+V; clipboard: copy only
    "insert_mode": "type",
    "trailing_space": True,
    # Stop automatically after this many seconds of silence once you have spoken (0 = never).
    "auto_stop_silence": 0,
    "max_minutes": 60,
    "sounds": True,
    "mic": "",                       # PipeWire node name; empty = system default
    "hotkey": "<Control><Super>space",
    "live_preview": True,
    # Always open the editor when you stop, so you can fix words before they are typed
    "edit_before_typing": False,
    # Mute speech much quieter than your own voice (people talking nearby, a TV)
    "ignore_background": True,
    # Floating button (tap to speak, drag anywhere); its last position
    "bubble": True,
    "bubble_pos": None,
    # Read aloud (bolo read / Ctrl+Super+R): speaks copied text in an Indian accent.
    # janeman | professional | neerja | ... (online Microsoft voices, no key) | offline-f | offline-m (Kokoro)
    "read_voice": "janeman",
    "read_speed": 2.0,               # 0.5 – 2.5, pitch stays natural
    "read_hotkey": "<Control><Super>r",
    "reader_pos": None,
}


class Config(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        self.load()

    def load(self):
        try:
            data = json.loads(CONFIG_FILE.read_text())
            self.update({k: v for k, v in data.items() if k in DEFAULTS})
        except (FileNotFoundError, ValueError):
            pass

    def save(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(self), indent=2))
        tmp.replace(CONFIG_FILE)
