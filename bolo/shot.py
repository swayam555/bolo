"""Screenshots that leave Bolo out.

GNOME has no "don't capture this window" switch, so Bolo makes its own windows transparent
(the floating button, pop-up, editor, settings), waits for the screen to redraw, takes the
screenshot with GNOME's own tool, and brings the windows back.

  bolo screenshot            GNOME's screenshot tool (pick an area, a window or the screen)
  bolo screenshot screen     the whole screen right now
  bolo stealth on | off      just hide / show Bolo's windows (other programs call this, e.g. Kunji)

GNOME Shell only accepts screenshot requests from a few well-known D-Bus names, so for the moment
it takes, this borrows org.gnome.Screenshot (what the GNOME Screenshot app uses). No extra
permission, no dialog.
"""
import os
import time

HIDE_DELAY = 0.30     # seconds for the compositor to draw a frame without Bolo's windows
NAME = "org.gnome.Screenshot"
SHELL = ("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot")


def default_path():
    from gi.repository import GLib
    pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~/Pictures")
    d = os.path.join(pics, "Screenshots")
    os.makedirs(d, exist_ok=True)
    base = time.strftime("Screenshot from %Y-%m-%d %H-%M-%S")
    p, n = os.path.join(d, base + ".png"), 1
    while os.path.exists(p):
        n += 1
        p = os.path.join(d, f"{base}-{n}.png")
    return p


def capture(mode="area", path=None):
    """Asks GNOME Shell for a screenshot and waits. Returns (ok, where_or_error)."""
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                          GLib.Variant("(su)", (NAME, 4)), GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 3000, None)
    if reply.unpack()[0] not in (1, 4):
        return False, "another screenshot program is busy"
    try:
        if mode == "screen":
            r = bus.call_sync(*SHELL, "Screenshot", GLib.Variant("(bbs)", (False, True, path or default_path())),
                              GLib.VariantType("(bs)"), Gio.DBusCallFlags.NONE, 20000, None)
        else:
            # GNOME's tool stays open until you take the shot or press Esc: no timeout
            r = bus.call_sync(*SHELL, "InteractiveScreenshot", None, GLib.VariantType("(bs)"),
                              Gio.DBusCallFlags.NONE, GLib.MAXINT32, None)
        ok, where = r.unpack()
        return bool(ok), where if ok else "cancelled"
    except GLib.Error as e:
        return False, e.message
    finally:
        try:
            bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReleaseName",
                          GLib.Variant("(s)", (NAME,)), None, Gio.DBusCallFlags.NONE, 3000, None)
        except GLib.Error:
            pass


def run(args, send, running):
    """`bolo screenshot [area|screen] [--out PATH] [--no-hide]`. `send` talks to the daemon."""
    mode = "screen" if "screen" in args else "area"
    path = args[args.index("--out") + 1] if "--out" in args else None
    hide = "--no-hide" not in args and running()
    if hide:
        send("stealth on")
        time.sleep(HIDE_DELAY)
    try:
        ok, where = capture(mode, path)
    finally:
        if hide:
            send("stealth off")
    print(where if ok else f"screenshot failed: {where}")
    return 0 if ok else 1
