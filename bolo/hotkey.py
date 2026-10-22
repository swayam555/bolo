"""Global shortcut through a GNOME custom keybinding that runs `bolo toggle`.

GNOME on Wayland gives apps no global key grab and Ubuntu 24.04's portal has
no GlobalShortcuts, so the shortcut lives in GNOME's own keyboard settings
(Settings → Keyboard → Custom Shortcuts shows it as "Bolo").
"""
import ast
import re
import subprocess
from pathlib import Path

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KEY_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/bolo/"
CUSTOM = f"{SCHEMA}.custom-keybinding:{KEY_PATH}"
def _bin():
    """The installed `bolo` command: ~/.local/bin (source install / pipx) or /usr/bin (.deb)."""
    import shutil
    local = Path.home() / ".local" / "bin" / "bolo"
    return local if local.exists() else Path(shutil.which("bolo") or "/usr/bin/bolo")


def pretty(accel):
    names = {"Control": "Ctrl", "Primary": "Ctrl", "Super": "Super", "Alt": "Alt", "Shift": "Shift"}
    mods = re.findall(r"<(\w+)>", accel)
    key = re.sub(r"<\w+>", "", accel)
    return "+".join([names.get(m, m) for m in mods] + [key[:1].upper() + key[1:]])


def _gs(*args):
    r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
    if r.returncode:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def supported():
    """GNOME custom shortcuts available (GNOME / Ubuntu / Pop!_OS desktops)."""
    try:
        return SCHEMA in _gs("list-schemas").split()
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return False


def conflicts(accel):
    out = subprocess.run(["gsettings", "list-recursively"], capture_output=True, text=True, timeout=10).stdout
    def norm(a):
        a = a.lower().replace("<primary>", "<control>").replace("<ctrl>", "<control>")
        return tuple(sorted(re.findall(r"<\w+>", a))), re.sub(r"<\w+>", "", a)
    want = norm(accel)
    hits = []
    for line in out.splitlines():
        if "custom-keybinding" in line:
            continue
        if any(norm(v) == want for v in re.findall(r"'([^']*<[^']+)'", line)):
            hits.append(" ".join(line.split()[:2]))
    return hits


def install(accel, command=None):
    if not re.fullmatch(r"(<\w+>)+\w+", accel or ""):
        return False, "Use GNOME format, e.g. <Control><Super>space"
    clash = conflicts(accel)
    if clash:
        return False, f"{pretty(accel)} is already used by: {clash[0]}"
    try:
        current = ast.literal_eval(_gs("get", SCHEMA, "custom-keybindings").replace("@as ", ""))
        if KEY_PATH not in current:
            _gs("set", SCHEMA, "custom-keybindings", str(current + [KEY_PATH]))
        _gs("set", CUSTOM, "name", "Bolo")
        _gs("set", CUSTOM, "command", command or f"{_bin()} toggle")
        _gs("set", CUSTOM, "binding", accel)
    except (RuntimeError, ValueError, SyntaxError) as e:
        return False, f"Could not set the shortcut: {e}"
    return True, f"Shortcut set: {pretty(accel)}"


def uninstall():
    try:
        current = ast.literal_eval(_gs("get", SCHEMA, "custom-keybindings").replace("@as ", ""))
        if KEY_PATH in current:
            current.remove(KEY_PATH)
            _gs("set", SCHEMA, "custom-keybindings", str(current))
        for k in ("name", "command", "binding"):
            _gs("reset", CUSTOM, k)
    except (RuntimeError, ValueError, SyntaxError):
        pass
