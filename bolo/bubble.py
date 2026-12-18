"""Floating Bolo button, like Wispr Flow's bubble on Android.

Tap to start or stop dictation, drag it anywhere, right-click for the Hub.
Like the pop-up, it is an override-redirect X11 window: it stays on top and
clicking it never takes keyboard focus from the app you are typing in.
"""
import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

DATA = Path(__file__).resolve().parent / "assets"
SIZE = 60
DRAG_THRESHOLD = 6
DEBUG = bool(os.environ.get("BOLO_DEBUG"))


def dbg(*a):
    if DEBUG:
        print("bubble:", *a, file=sys.stderr, flush=True)


class Bubble:
    def __init__(self, on_tap, on_menu, on_moved, pos=None):
        self.on_tap, self.on_menu, self.on_moved = on_tap, on_menu, on_moved
        self.icons = {
            "idle": GdkPixbuf.Pixbuf.new_from_file_at_size(str(DATA / "bolo.svg"), SIZE, SIZE),
            "listening": GdkPixbuf.Pixbuf.new_from_file_at_size(str(DATA / "bolo-active.svg"), SIZE, SIZE),
        }
        self.icons["busy"] = self.icons["idle"].copy()
        self.icons["idle"].saturate_and_pixelate(self.icons["busy"], 0.3, False)

        self.win = w = Gtk.Window(type=Gtk.WindowType.POPUP)
        w.set_title("Bolo bubble")
        w.set_wmclass("bolo-bubble", "Bolo-bubble")
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.set_app_paintable(True)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)
        w.set_keep_above(True)
        w.set_size_request(SIZE, SIZE)
        css = Gtk.CssProvider()
        css.load_from_data(b"#bolo-bubble { background: transparent; }")
        w.set_name("bolo-bubble")
        w.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        box = Gtk.EventBox()
        box.set_visible_window(False)
        box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                       | Gdk.EventMask.POINTER_MOTION_MASK)
        box.connect("button-press-event", self._press)
        box.connect("motion-notify-event", self._motion)
        box.connect("button-release-event", self._release)
        self.image = Gtk.Image.new_from_pixbuf(self.icons["idle"])
        box.add(self.image)
        w.add(box)
        w.set_tooltip_text("Janeman AI: tap to speak · drag to move · right-click for the menu")
        w.connect("realize", lambda *_: w.get_window().set_cursor(
            Gdk.Cursor.new_from_name(w.get_display(), "pointer")))

        self.drag = None
        self.state = "idle"
        self.pos = self._clamp(*pos) if pos else self._default_pos()

    def _workarea(self):
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        return mon.get_workarea()

    def _default_pos(self):
        a = self._workarea()
        return a.x + a.width - SIZE - 18, a.y + a.height // 2 - SIZE // 2

    def _clamp(self, x, y):
        a = self._workarea()
        return (max(a.x, min(int(x), a.x + a.width - SIZE)),
                max(a.y, min(int(y), a.y + a.height - SIZE)))

    def show(self):
        self.win.show_all()
        self.win.move(*self.pos)

    def hide(self):
        self.win.hide()

    @property
    def visible(self):
        return self.win.get_visible()

    def center(self):
        x, y = self.pos
        return [x + SIZE // 2, y + SIZE // 2]

    def set_state(self, state):
        self.state = state
        self.image.set_from_pixbuf(self.icons.get(state, self.icons["idle"]))

    # tap vs drag
    def _press(self, _w, ev):
        dbg("press", ev.button, ev.x_root, ev.y_root)
        if ev.button == 1:
            self.drag = {"rx": ev.x_root, "ry": ev.y_root, "x": self.pos[0], "y": self.pos[1], "moved": False}
        elif ev.button == 3:
            self.on_menu(ev)          # the menu needs this click to open (a "trigger event")
        return True

    def _motion(self, _w, ev):
        d = self.drag
        dbg("motion", ev.x_root, ev.y_root, bool(d))
        if not d:
            return False
        dx, dy = ev.x_root - d["rx"], ev.y_root - d["ry"]
        if not d["moved"] and abs(dx) + abs(dy) < DRAG_THRESHOLD:
            return True
        d["moved"] = True
        self.pos = self._clamp(d["x"] + dx, d["y"] + dy)
        self.win.move(*self.pos)
        return True

    def _release(self, _w, ev):
        dbg("release", ev.button, ev.x_root, ev.y_root)
        d, self.drag = self.drag, None
        if ev.button != 1 or not d:
            return True
        if d["moved"]:
            self.on_moved(list(self.pos))
        else:
            GLib.idle_add(lambda: self.on_tap() or False)
        return True
