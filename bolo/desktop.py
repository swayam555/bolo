"""Menu entries, icon and start-at-login for the current user.

The .deb installs the menu entries system-wide; a source or pipx install gets them in
~/.local/share. Start-at-login is always per user (the setup window asks)."""
import shutil
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
HOME = Path.home()
APPS = HOME / ".local" / "share" / "applications"
ICONS = HOME / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps"
AUTOSTART = HOME / ".config" / "autostart" / "bolo.desktop"
SYSTEM_ENTRY = Path("/usr/share/applications/bolo.desktop")


def bolo_bin():
    local = HOME / ".local" / "bin" / "bolo"
    return str(local if local.exists() else shutil.which("bolo") or "/usr/bin/bolo")


def _fill(name, bin_path, icon):
    return (ASSETS / name).read_text().replace("@BIN@", bin_path).replace("@ICON@", icon)


def install_menu_entries():
    """Menu entries + icon in ~/.local/share (skipped when the .deb already installed them)."""
    if SYSTEM_ENTRY.exists():
        return False
    APPS.mkdir(parents=True, exist_ok=True)
    ICONS.mkdir(parents=True, exist_ok=True)
    icon = ICONS / "bolo.svg"
    shutil.copy(ASSETS / "bolo.svg", icon)
    for f in ("bolo.desktop", "bolo-hub.desktop"):
        (APPS / f).write_text(_fill(f, bolo_bin(), str(icon)))
    return True


def set_autostart(on):
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text(_fill("bolo-autostart.desktop", bolo_bin(), "bolo"))
    else:
        AUTOSTART.unlink(missing_ok=True)


def autostart_on():
    return AUTOSTART.exists()
