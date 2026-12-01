"""Puts text into whatever window has keyboard focus.

On GNOME Wayland apps cannot fake key presses, and ydotool needs root for
/dev/uinput. GNOME's own remote-desktop D-Bus API (org.gnome.Mutter.RemoteDesktop,
the one gnome-remote-desktop uses) accepts keysyms from the user's session
with no root and no prompt, so Bolo uses that. Elsewhere it falls back to
wtype / xdotool, and finally to the clipboard.
"""
import shutil
import subprocess
import time

KS_RETURN, KS_TAB, KS_SHIFT, KS_CTRL, KS_V = 0xff0d, 0xff09, 0xffe1, 0xffe3, 0x76
KS_BACKSPACE = 0xff08


class MutterKeyboard:
    BUS = "org.gnome.Mutter.RemoteDesktop"
    PATH = "/org/gnome/Mutter/RemoteDesktop"
    SESSION = "org.gnome.Mutter.RemoteDesktop.Session"

    def __init__(self):
        from gi.repository import Gio
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)

    @classmethod
    def available(cls):
        try:
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            r = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "NameHasOwner", GLib.Variant("(s)", (cls.BUS,)), None, 0, 1000, None)
            return r.unpack()[0]
        except Exception:
            return False

    def _call(self, path, iface, method, args=None):
        return self.bus.call_sync(self.BUS, path, iface, method, args, None, 0, 5000, None)

    def send(self, events):
        """events: list of (keysym, pressed)."""
        from gi.repository import GLib
        sp = self._call(self.PATH, "org.gnome.Mutter.RemoteDesktop", "CreateSession").unpack()[0]
        try:
            self._call(sp, self.SESSION, "Start")
            for ks, down in events:
                self._call(sp, self.SESSION, "NotifyKeyboardKeysym", GLib.Variant("(ub)", (ks, down)))
        finally:
            try:
                self._call(sp, self.SESSION, "Stop")
            except Exception:
                pass


def tap(ks, mods=()):
    return [(m, True) for m in mods] + [(ks, True), (ks, False)] + [(m, False) for m in reversed(mods)]


def keysym_events(text):
    ev = []
    for ch in text:
        if ch == "\n":
            ev += tap(KS_RETURN, (KS_SHIFT,))  # Shift+Enter = new line without sending, in chat apps
        elif ch == "\t":
            ev += tap(KS_TAB)
        else:
            ev += tap(ord(ch))
    return ev


def is_typeable(text):
    return all(0x20 <= ord(c) < 0x7f or c in "\n\t" for c in text)


def clipboard_get():
    if shutil.which("wl-paste"):
        r = subprocess.run(["wl-paste", "-n"], capture_output=True, timeout=2)
        return r.stdout if r.returncode == 0 else None
    return None


def clipboard_set(data):
    if isinstance(data, str):
        data = data.encode()
    if shutil.which("wl-copy"):
        subprocess.run(["wl-copy"], input=data, timeout=2)
    elif shutil.which("xclip"):
        subprocess.run(["xclip", "-selection", "clipboard"], input=data, timeout=2)
    else:
        raise RuntimeError("no clipboard tool (install wl-clipboard)")


class Inserter:
    """clip_get/clip_set can be swapped in. The daemon passes GTK clipboard
    functions: wl-copy and wl-paste on GNOME briefly steal keyboard focus
    to own the clipboard, which could send a Ctrl+V to the wrong place."""

    def __init__(self, clip_get=clipboard_get, clip_set=clipboard_set):
        self.clip_get, self.clip_set = clip_get, clip_set
        self.kb = MutterKeyboard() if MutterKeyboard.available() else None
        self.backend = "mutter" if self.kb else ("wtype" if shutil.which("wtype") else
                                                ("xdotool" if shutil.which("xdotool") else "clipboard"))

    def insert(self, text, mode="type", press_enter=False):
        """Returns 'inserted' or 'copied'."""
        if not text and not press_enter:
            return "no_text"
        if mode == "clipboard" or self.backend == "clipboard":
            self.clip_set(text)
            return "copied"
        if mode == "type" and is_typeable(text):
            self._type(text)
        else:
            self._paste(text)
        if press_enter:
            time.sleep(0.05)
            self._keys(tap(KS_RETURN))
        return "inserted"

    def erase(self, n):
        """Press BackSpace n times (undo of what was just typed). False if this backend can't."""
        if n <= 0:
            return True
        if self.kb:
            self.kb.send([e for _ in range(n) for e in tap(KS_BACKSPACE)])
        elif self.backend == "wtype":
            subprocess.run(["wtype"] + ["-k", "BackSpace"] * n, timeout=30)
        elif self.backend == "xdotool":
            subprocess.run(["xdotool", "key", "--delay", "2"] + ["BackSpace"] * n, timeout=30)
        else:
            return False
        return True

    def _keys(self, events):
        if self.kb:
            self.kb.send(events)

    def _type(self, text):
        if self.kb:
            self.kb.send(keysym_events(text))
        elif self.backend == "wtype":
            subprocess.run(["wtype", "--", text], timeout=30)
        else:
            subprocess.run(["xdotool", "type", "--delay", "2", "--", text], timeout=30)

    def _paste(self, text):
        old = self.clip_get()
        self.clip_set(text)
        time.sleep(0.08)
        if self.kb:
            self.kb.send(tap(KS_V, (KS_CTRL,)))
        elif self.backend == "wtype":
            subprocess.run(["wtype", "-M", "ctrl", "v", "-m", "ctrl"], timeout=5)
        else:
            subprocess.run(["xdotool", "key", "ctrl+v"], timeout=5)
        if old is not None:
            time.sleep(0.4)  # let the target app read the clipboard before restoring it
            self.clip_set(old)
