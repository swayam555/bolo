"""Microphone capture with both backends: PipeWire (pw-record) and ALSA (arecord, used on
PulseAudio systems such as Ubuntu 22.04). Needs a microphone; skipped without the tool."""
import shutil
import time

import numpy as np
import pytest

from bolo.audio import RATE, Recorder, capture_backend


@pytest.mark.parametrize("backend,tool", [("pipewire", "pw-record"), ("alsa", "arecord")])
def test_capture_backend_records(monkeypatch, backend, tool):
    if not shutil.which(tool):
        pytest.skip(f"{tool} not installed")
    monkeypatch.setenv("BOLO_AUDIO_BACKEND", backend)
    monkeypatch.delenv("BOLO_AUDIO_FILE", raising=False)
    assert capture_backend() == backend
    got = []
    r = Recorder(lambda chunk, rms: got.append(chunk))
    r.start()
    time.sleep(1.5)
    r.stop()
    assert r.error is None, r.error
    audio = np.concatenate(got)
    assert audio.dtype == np.float32 and len(audio) > 0.8 * RATE    # ~1.3 s after start-up and skip
