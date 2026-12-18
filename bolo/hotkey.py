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
# the second shortcut: read the copied text aloud (or pause/resume it)
READ = {"key_path": KEY_PATH.replace("/bolo/", "/bolo-read/"), "name": "Janeman AI read aloud", "action": "read"}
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


def conflicts(accel, ignore=()):
    out = subprocess.run(["gsettings", "list-recursively"], capture_output=True, text=True, timeout=10).stdout
    def norm(a):
        a = a.lower().replace("<primary>", "<control>").replace("<ctrl>", "<control>")
        return tuple(sorted(re.findall(r"<\w+>", a))), re.sub(r"<\w+>", "", a)
    want = norm(accel)
    hits = []
    for line in out.splitlines():
        if "custom-keybinding" in line:
            continue
        if any(i in line for i in ignore):
            continue
        if any(norm(v) == want for v in re.findall(r"'([^']*<[^']+)'", line)):
            hits.append(" ".join(line.split()[:2]))
    return hits


def _other_custom_bindings(accel, key_path):
    """Other GNOME custom shortcuts (Kunji, scripts...) already using accel."""
    try:
        paths = ast.literal_eval(_gs("get", SCHEMA, "custom-keybindings").replace("@as ", ""))
    except (RuntimeError, ValueError, SyntaxError, OSError):
        return []
    want = accel.lower().replace("<primary>", "<control>").replace("<ctrl>", "<control>")
    hits = []
    for path in paths:
        if path == key_path:
            continue
        try:
            b = _gs("get", f"{SCHEMA}.custom-keybinding:{path}", "binding").strip("'").lower()
        except (RuntimeError, OSError):
            continue
        b = b.replace("<primary>", "<control>").replace("<ctrl>", "<control>")
        if sorted(re.findall(r"<\w+>", b)) == sorted(re.findall(r"<\w+>", want)) and \
                re.sub(r"<\w+>", "", b) == re.sub(r"<\w+>", "", want):
            hits.append(_gs("get", f"{SCHEMA}.custom-keybinding:{path}", "name").strip("'"))
    return hits


def install(accel, command=None, key_path=KEY_PATH, name="Bolo", action="toggle"):
    if not re.fullmatch(r"(<\w+>)+\w+", accel or ""):
        return False, "Use GNOME format, e.g. <Control><Super>space"
    clash = conflicts(accel) + [f"custom shortcut '{n}'" for n in _other_custom_bindings(accel, key_path)]
    if clash:
        return False, f"{pretty(accel)} is already used by: {clash[0]}"
    custom = f"{SCHEMA}.custom-keybinding:{key_path}"
    try:
        current = ast.literal_eval(_gs("get", SCHEMA, "custom-keybindings").replace("@as ", ""))
        if key_path not in current:
            _gs("set", SCHEMA, "custom-keybindings", str(current + [key_path]))
        _gs("set", custom, "name", name)
        _gs("set", custom, "command", command or f"{_bin()} {action}")
        _gs("set", custom, "binding", accel)
    except (RuntimeError, ValueError, SyntaxError) as e:
        return False, f"Could not set the shortcut: {e}"
    return True, f"Shortcut set: {pretty(accel)}"


def install_read(accel):
    return install(accel, key_path=READ["key_path"], name=READ["name"], action=READ["action"])


def uninstall():
    for key_path in (KEY_PATH, READ["key_path"]):
        try:
            current = ast.literal_eval(_gs("get", SCHEMA, "custom-keybindings").replace("@as ", ""))
            if key_path in current:
                current.remove(key_path)
                _gs("set", SCHEMA, "custom-keybindings", str(current))
            for k in ("name", "command", "binding"):
                _gs("reset", f"{SCHEMA}.custom-keybinding:{key_path}", k)
        except (RuntimeError, ValueError, SyntaxError):
            pass
