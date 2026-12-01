"""The mouse wheel must not change dropdowns or number boxes in Settings (it once switched the
microphone to a dead one). Needs a display, so it runs through tests/run_isolated.sh."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("BOLO_E2E") != "1", reason="needs the invisible session")


def test_wheel_does_not_change_dropdown_or_spinbox():
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("scroll_probe.py"))],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "OK" in r.stdout, r.stdout + r.stderr
