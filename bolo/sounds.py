"""Short start/stop chimes, generated once and played with pw-play."""
import subprocess
import wave

import numpy as np

from .config import DATA_DIR

RATE = 44100


def _tone(freqs, dur=0.09, vol=0.18):
    out = []
    for f in freqs:
        t = np.arange(int(RATE * dur)) / RATE
        env = np.minimum(1, t / 0.008) * np.exp(-t * 28)
        out.append(np.sin(2 * np.pi * f * t) * env * vol)
    return np.concatenate(out)


def _path(name):
    p = DATA_DIR / "sounds" / f"{name}.wav"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        data = _tone([660, 990]) if name == "start" else _tone([880, 587])
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((data * 32767).astype(np.int16).tobytes())
    return p


def play(name):
    try:
        subprocess.Popen(["pw-play", str(_path(name))], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
