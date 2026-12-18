"""bolo toggle | start | stop | cancel | hub [page] | status | quit | daemon | transcribe FILE | hotkey [ACCEL]"""
import json
import os
import socket
import subprocess
import sys
import time

from .config import DATA_DIR, socket_path

USAGE = """Bolo: voice typing for Linux (Hindi/English → English letters)

  bolo toggle          start listening, or stop and type (bind this to a key / the icon)
  bolo start | stop    explicit start / stop
  bolo cancel          stop without typing anything
  bolo edit            stop and open the text in the editor (fix words, then Insert)
  bolo undo [raw]      erase the last dictation (raw: replace it with the untouched transcript)
  bolo learn WORD      teach a word (names, brands); WRONG=RIGHT teaches a correction
  bolo screenshot [screen]  take a screenshot with Bolo's button and windows hidden (--out FILE)
  bolo stealth on|off  hide / show Bolo's windows (for other programs' screenshots)
  bolo read            read the copied text aloud (Indian accent); again: pause / resume
  bolo read FILE | -   read a file, or text from stdin ("bolo read --text 'hello'" for a string)
  bolo player CMD      play pause toggle back [S] forward [S] faster slower speed 0.5-2.5
                       next prev sentence N seek S show close status
  bolo voice [NAME]    show or set the read-aloud voice (janeman, professional, neerja, ...; no NAME lists them)
  bolo hub [page]      open the window (home, dictionary, snippets, style, settings); hub close: close it
  bolo bubble on|off    show or hide the floating button
  bolo status          show state as JSON
  bolo quit            stop the background app
  bolo transcribe F    transcribe a 16 kHz wav file and print formatted text
  bolo hotkey [ACCEL]  set the global shortcut (default <Control><Super>space)
  bolo hotkey read [ACCEL]  set the read-aloud shortcut (default <Control><Super>r)
  bolo setup [--lite]  download the speech models in the terminal (the app also asks on first run)
  bolo key [KEY]       save a free Groq key for the online engine (no KEY: remove it)
  bolo key gemini [K]  save a free Google Gemini key (Google may use free-tier audio to improve its products)
  bolo engine [NAME]   show or set the online engine: groq (default) or gemini
"""


def send(cmd, timeout=12):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(socket_path())
    s.sendall(cmd.encode())
    data = b""
    while not data.endswith(b"\n"):
        part = s.recv(65536)
        if not part:
            break
        data += part
    s.close()
    return json.loads(data or b"{}")


def running():
    """True if a daemon is up. A busy daemon that is slow to answer still counts:
    starting a second copy because of a timeout is how duplicates happen."""
    try:
        send("ping", 15)
        return True
    except (FileNotFoundError, ConnectionRefusedError):
        return _locked()
    except OSError:
        return True


def _locked():
    import fcntl
    try:
        with open(socket_path() + ".lock", "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except OSError:
        return True


def spawn_daemon():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GDK_BACKEND="x11")
    logf = open(DATA_DIR / "bolo.log", "ab")
    subprocess.Popen([sys.executable, "-m", "bolo", "daemon"], env=env, stdout=logf, stderr=logf,
                     stdin=subprocess.DEVNULL, start_new_session=True,
                     cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    deadline = time.time() + 60  # model loading can be slow on a busy machine
    while time.time() < deadline:
        time.sleep(0.2)
        try:
            send("ping", 15)
            return True
        except OSError:
            pass
    return False


def fix_snap_env():
    """Terminals packaged as snaps (VS Code…) leak GTK/GIO paths that crash GTK apps."""
    for k in [k for k in os.environ if k.endswith("_VSCODE_SNAP_ORIG")]:
        orig = os.environ.pop(k)
        name = k[:-len("_VSCODE_SNAP_ORIG")]
        if orig:
            os.environ[name] = orig
        else:
            os.environ.pop(name, None)
    if os.environ.get("SNAP") or "/snap/" in os.environ.get("GSETTINGS_SCHEMA_DIR", ""):
        for k in ("GSETTINGS_SCHEMA_DIR", "GTK_EXE_PREFIX", "GTK_PATH", "GIO_MODULE_DIR",
                  "GTK_IM_MODULE_FILE", "LOCPATH", "SNAP"):
            os.environ.pop(k, None)


def main(argv=None):
    fix_snap_env()
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    cmd = argv[0]
    if cmd == "daemon":
        os.environ.setdefault("GDK_BACKEND", "x11")
        from .daemon import main as dmain
        dmain()
        return 0
    if cmd == "transcribe":
        from .audio import load_wav
        from .config import Config
        from .engine import Transcriber, transcribe_file
        from .formatter import format_text
        from .store import Store
        cfg, store = Config(), Store()
        t = Transcriber(cfg["model"], cfg["cpu_threads"])
        for f in argv[1:]:
            raw = transcribe_file(t, load_wav(f))
            print(format_text(raw, cfg, store.entries(False), store.entries(True)).text)
        return 0
    if cmd == "setup" and "--voice" in argv:
        from . import models
        return models.setup_cli("voice")
    if cmd == "setup":
        from . import desktop, models
        rc = models.setup_cli("lite" if "--lite" in argv else "standard")
        if rc == 0:
            if "--lite" in argv:
                from .config import Config
                cfg = Config()
                cfg["english_model"] = cfg["hindi_model"] = ""
                cfg.save()
            desktop.install_menu_entries()
        return rc
    if cmd == "screenshot":
        from . import shot
        return shot.run(argv[1:], lambda c: send(c, 5) if running() else {}, running)
    if cmd == "engine":
        from .config import Config
        cfg = Config()
        if len(argv) > 1 and argv[1] in ("groq", "gemini"):
            cfg["online_engine"] = argv[1]
            cfg.save()
        print(f"Online engine: {cfg['online_engine']} (restart Bolo to apply: bolo quit)")
        return 0
    if cmd == "key" and len(argv) > 1 and argv[1] == "gemini":
        from . import cloud
        cloud.save_gemini_key(argv[2] if len(argv) > 2 else "")
        print("Gemini key saved." if cloud.load_gemini_key() else "Gemini key removed.")
        return 0
    if cmd == "key":
        from . import cloud
        cloud.save_key(argv[1] if len(argv) > 1 else "")
        print("Groq key saved: the online engine is on." if cloud.load_key() else "Key removed: offline only.")
        return 0
    if cmd == "voice":
        from .config import Config
        from .speech import VOICES
        cfg = Config()
        if len(argv) > 1:
            if argv[1] not in VOICES:
                print("Voices: " + ", ".join(VOICES))
                return 1
            cfg["read_voice"] = argv[1]
            cfg.save()
        for k, (_e, _n, label, *_o) in VOICES.items():
            print(("* " if k == cfg["read_voice"] else "  ") + f"{k:10} {label}")
        if any(VOICES[k][0] == "kokoro" for k in [cfg["read_voice"]]):
            from . import models
            if not models.installed("kokoro"):
                print("The offline voice is not downloaded yet: run `bolo setup --voice`.")
        return 0
    if cmd == "hotkey" and len(argv) > 1 and argv[1] == "read":
        from . import hotkey
        from .config import Config
        cfg = Config()
        accel = argv[2] if len(argv) > 2 else cfg["read_hotkey"]
        ok, msg = hotkey.install_read(accel)
        if ok:
            cfg["read_hotkey"] = accel
            cfg.save()
        print(msg.replace("Shortcut set", "Read-aloud shortcut set"))
        return 0 if ok else 1
    if cmd == "hotkey":
        from . import hotkey
        from .config import Config
        cfg = Config()
        accel = argv[1] if len(argv) > 1 else cfg["hotkey"]
        ok, msg = hotkey.install(accel)
        if ok:
            cfg["hotkey"] = accel
            cfg.save()
        print(msg)
        return 0 if ok else 1
    if cmd == "read":
        rest = argv[1:]
        text = None
        if rest[:1] == ["-"]:
            text = sys.stdin.read()
        elif rest[:1] == ["--text"]:
            text = " ".join(rest[1:])
        elif rest and rest[0] != "clip":
            try:
                with open(rest[0], encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError as e:
                print(f"bolo read: {e}", file=sys.stderr)
                return 1
        if text is not None:
            # the socket carries one short line: hand the text over in a private file
            import tempfile
            d = os.path.dirname(socket_path())
            fd, path = tempfile.mkstemp(prefix="bolo-read-", suffix=".txt", dir=d)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            argv = ["read", "file:" + path]
    if cmd == "player":
        argv = ["read", *(argv[1:] or ["status"])]
        if not running():
            print(json.dumps({"ok": False, "state": "not running"}))
            return 1
    if not running():
        if cmd in ("status", "quit", "stop", "cancel", "edit", "undo", "stealth"):
            print(json.dumps({"ok": False, "state": "not running"}))
            return 1 if cmd == "status" else 0
        from . import models
        if models.missing("lite"):
            # first run: no speech model yet, so show the setup window before starting
            os.environ.setdefault("GDK_BACKEND", "x11")   # like the app's other windows
            from .setup_window import run as setup
            if not setup():
                return 1
        if not spawn_daemon():
            print(f"Bolo did not start; see {DATA_DIR / 'bolo.log'}", file=sys.stderr)
            return 1
    r = send(" ".join(argv))
    if cmd == "status" or not r.get("ok") or (cmd == "player" and argv[1:2] == ["status"]):
        print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r.get("ok") else 1
