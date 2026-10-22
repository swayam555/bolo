"""First run, as a new user meets it: no speech model yet, `bolo toggle` opens the setup
window, the user picks Lite, unticks the shortcut and clicks "Download and start" with the
real pointer. The model is downloaded (from a local stand-in for Hugging Face serving the
real files) and checksum-verified; then Bolo starts and a dictation is typed.

A damaged download must be refused. HOME, the config/data/models folders and GNOME
settings are all temporary, so the user's real setup is never touched. BOLO_E2E=1 only."""
import json
import os
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_e2e import FIX, ROOT, _pointer_click, tstate, wait, wait_for_quiet

pytestmark = pytest.mark.skipif(os.environ.get("BOLO_E2E") != "1", reason="set BOLO_E2E=1")
REAL_MODELS = Path.home() / ".local" / "share" / "bolo" / "models"


class FakeHub(SimpleHTTPRequestHandler):
    """/{repo}/resolve/{rev}/{file} → the tested local copy of that model's file."""
    damage = False

    def log_message(self, *a):
        pass

    def translate_path(self, path):
        from bolo.models import CATALOG
        parts = path.strip("/").split("/")
        repo, fname = "/".join(parts[:2]), parts[-1]
        name = next(n for n, s in CATALOG.items() if s["repo"] == repo)
        return str(REAL_MODELS / name / fname)

    def copyfile(self, src, dst):
        data = src.read()
        if self.damage and len(data) > 1000:
            data = data[:500] + b"X" + data[501:]
        dst.write(data)


@pytest.fixture()
def hub():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(FakeHub, directory=str(REAL_MODELS)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}" + "/{repo}/resolve/{rev}/{file}"
    FakeHub.damage = False
    srv.shutdown()


@pytest.fixture()
def newuser(tmp_path, hub):
    home = tmp_path / "home"
    (home / "cfg").mkdir(parents=True)
    (home / "cfg" / "config.json").write_text(json.dumps({"sounds": False, "bubble": False}))
    env = dict(os.environ, HOME=str(home), BOLO_CONFIG_DIR=str(home / "cfg"), BOLO_DATA_DIR=str(home / "data"),
               BOLO_MODELS_DIR=str(home / "models"), BOLO_SOCKET=str(tmp_path / "s.sock"),
               BOLO_MODEL_URL=hub, BOLO_SETUP_STATE=str(tmp_path / "setup.json"),
               GSETTINGS_BACKEND="memory", BOLO_AUDIO_FILE=str(FIX / "tum.wav"),
               BOLO_AUDIO_SPEED="2", BOLO_AUDIO_TAIL="0.5")
    yield env, tmp_path
    subprocess.run([sys.executable, "-m", "bolo", "quit"], env=env, cwd=ROOT, capture_output=True, timeout=30)


def setup_state(tmp):
    try:
        return json.loads((tmp / "setup.json").read_text())
    except (FileNotFoundError, ValueError):
        return {}


@pytest.fixture()
def target(tmp_path):
    wait_for_quiet()
    f = tmp_path / "t.json"
    p = subprocess.Popen([sys.executable, str(ROOT / "tests" / "e2e_target.py"), str(f)])
    assert wait(lambda: f.exists() and json.loads(f.read_text())["focused"], 5)
    yield p, f
    p.terminate()


def test_first_run_setup_then_dictate(newuser, target):
    env, tmp = newuser
    home = Path(env["HOME"])
    toggle = subprocess.Popen([sys.executable, "-m", "bolo", "toggle"], env=env, cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    st = wait(lambda: (s := setup_state(tmp)).get("go") and s, 30)
    assert st, "the setup window did not open"
    assert not (home / "models" / "swift").exists()
    _pointer_click(*st["lite"])
    _pointer_click(*st["shortcut"])          # untick: no global shortcut in this test
    _pointer_click(*st["go"])
    assert wait(lambda: setup_state(tmp).get("progress", 0) > 0 or (home / "models" / "swift").exists(), 30), \
        ("download never started", setup_state(tmp))
    assert wait(lambda: (home / "models" / "swift" / "model.bin").exists(), 60), ("download stalled", setup_state(tmp))
    try:
        out, _ = toggle.communicate(timeout=90)
    except subprocess.TimeoutExpired:
        toggle.kill()
        out = toggle.communicate()[0]
        log = (home / "data" / "bolo.log").read_text() if (home / "data" / "bolo.log").exists() else "(no log)"
        pytest.fail(f"bolo toggle did not return after setup\n--- toggle output\n{out}\n--- daemon log\n{log[-3000:]}")
    assert toggle.returncode == 0, out
    assert (home / "models" / "swift" / "model.bin").stat().st_size == 76396677
    assert not (home / "models" / "small.en").exists(), "Lite must not download the big models"
    cfg = json.loads((home / "cfg" / "config.json").read_text())
    assert cfg["english_model"] == "" and cfg["hindi_model"] == ""
    assert (home / ".config" / "autostart" / "bolo.desktop").exists()
    assert (home / ".local" / "share" / "applications" / "bolo.desktop").exists()
    # the toggle that opened setup went on to start a dictation; stop it and check the typing
    assert wait(lambda: json.loads(subprocess.run([sys.executable, "-m", "bolo", "status"], env=env, cwd=ROOT,
                capture_output=True, text=True).stdout or "{}").get("state") == "listening", 30)
    time.sleep(2.5)
    subprocess.run([sys.executable, "-m", "bolo", "stop"], env=env, cwd=ROOT, capture_output=True, timeout=30)
    assert wait(lambda: tstate(target)["text"] == "Tum kya kar rahe ho? ", 30), tstate(target)


def test_damaged_download_is_refused(newuser):
    env, tmp = newuser
    FakeHub.damage = True
    p = subprocess.Popen([sys.executable, "-m", "bolo", "toggle"], env=env, cwd=ROOT,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    st = wait(lambda: (s := setup_state(tmp)).get("go") and s, 30)
    _pointer_click(*st["lite"])
    _pointer_click(*st["go"])
    st = wait(lambda: "checksum" in (s := setup_state(tmp)).get("message", "") and s, 60)
    assert st and st["go_label"] == "Try again", setup_state(tmp)
    assert not (Path(env["HOME"]) / "models" / "swift").exists(), "a damaged model was installed"
    p.terminate()
    p.wait(10)
