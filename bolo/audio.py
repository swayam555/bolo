"""Microphone capture through PipeWire (pw-record), 16 kHz mono float32."""
import os
import subprocess
import threading
import time
import wave

import numpy as np

RATE = 16000
CHUNK = 800  # 50 ms


class LevelMeter:
    """DC removal plus a simple speech detector against an adaptive noise floor.

    Some laptop mics (this one included) carry a large DC offset, so raw RMS
    is meaningless until the mean is removed.
    """

    def __init__(self):
        self.dc = None
        self.floor = 0.004
        self.last_speech = None
        self.heard_speech = False

    def process(self, chunk, now):
        m = float(chunk.mean())
        self.dc = m if self.dc is None else 0.9 * self.dc + 0.1 * m
        chunk = chunk - self.dc
        rms = float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0
        # the noise floor drops quickly to quiet levels and rises slowly
        rate = 0.3 if rms < self.floor else 0.002
        self.floor += rate * (rms - self.floor)
        if rms > max(0.012, self.floor * 3.5):
            self.last_speech = now
            self.heard_speech = True
        return chunk, rms


class Recorder:
    """Runs pw-record and calls on_chunk(float32 array, rms) for every 50 ms."""

    SKIP_START = 0.1  # seconds dropped at the start (echo of the start chime, button clicks)

    def __init__(self, on_chunk, mic=""):
        self.on_chunk = on_chunk
        self.skipped = 0
        self.mic = mic
        self.proc = None
        self.thread = None
        self.running = False
        self.meter = LevelMeter()
        self.error = None

    def start(self):
        self.running = True
        src = os.environ.get("BOLO_AUDIO_FILE")
        target = self._file_loop if src else self._pw_loop
        self.thread = threading.Thread(target=target, args=(src,) if src else (), daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.thread:
            self.thread.join(2)

    def _emit(self, raw):
        if self.skipped < self.SKIP_START * RATE and not os.environ.get("BOLO_AUDIO_FILE"):
            self.skipped += len(raw)
            return
        chunk, rms = self.meter.process(raw, time.monotonic())
        self.on_chunk(chunk.astype(np.float32), rms)

    def _pw_loop(self):
        if capture_backend() == "pipewire":
            cmd = ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "f32", "--latency", "50ms"]
            if self.mic:
                cmd += ["--target", self.mic]
            cmd.append("-")
        else:
            # PulseAudio systems (Ubuntu 22.04, Linux Mint 21): ALSA's default device goes through PulseAudio
            cmd = ["arecord", "-q", "-t", "raw", "-f", "FLOAT_LE", "-r", str(RATE), "-c", "1", "--buffer-time=50000"]
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            self.error = f"{cmd[0]} not found (install pipewire-bin or alsa-utils)"
            return
        need = CHUNK * 4
        buf = b""
        while self.running:
            data = self.proc.stdout.read1(need) if hasattr(self.proc.stdout, "read1") else self.proc.stdout.read(need)
            if not data:
                if self.running:
                    self.error = "microphone stream ended"
                break
            buf += data
            n = len(buf) // need * need
            if n:
                self._emit(np.frombuffer(buf[:n], dtype=np.float32))
                buf = buf[n:]

    def _file_loop(self, path):
        # Test hook: BOLO_AUDIO_FILE plays a 16 kHz mono wav as if it were the mic.
        speed = float(os.environ.get("BOLO_AUDIO_SPEED", "1"))
        with wave.open(path) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        tail = int(float(os.environ.get("BOLO_AUDIO_TAIL", "1.0")) * RATE)
        pcm = np.concatenate([pcm, np.zeros(tail, np.float32)])
        t0 = time.monotonic()
        for i in range(0, len(pcm), CHUNK):
            if not self.running:
                return
            self._emit(pcm[i:i + CHUNK])
            delay = t0 + (i + CHUNK) / RATE / speed - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        # then silence until stopped, like a real mic
        while self.running:
            self._emit(np.zeros(CHUNK, np.float32))
            time.sleep(CHUNK / RATE / speed)


def capture_backend():
    """"pipewire" (pw-record) when PipeWire handles audio, else "alsa" (arecord, which also
    reaches PulseAudio). BOLO_AUDIO_BACKEND=pipewire|alsa overrides."""
    import shutil
    forced = os.environ.get("BOLO_AUDIO_BACKEND")
    if forced in ("pipewire", "alsa"):
        return forced
    if not shutil.which("pw-record"):
        return "alsa"
    try:
        # PipeWire is the audio server when its PulseAudio replacement runs; on older systems
        # PipeWire may run for screen sharing only, while PulseAudio owns the microphone
        r = subprocess.run(["pgrep", "-x", "-u", str(os.getuid()), "pipewire-pulse"], capture_output=True, timeout=3)
        if r.returncode == 0:
            return "pipewire"
        r = subprocess.run(["pgrep", "-x", "-u", str(os.getuid()), "pulseaudio"], capture_output=True, timeout=3)
        return "alsa" if r.returncode == 0 and shutil.which("arecord") else "pipewire"
    except (OSError, subprocess.SubprocessError):
        return "pipewire"


def load_wav(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
