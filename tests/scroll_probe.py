"""Run by test_hub_scroll.py in its own interpreter: sends mouse-wheel events to a dropdown and a
number box, before and after bolo.hub._lock_scroll. Prints OK when only the locked ones stay put."""
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bolo.hub import _lock_scroll  # noqa: E402


def wheel(widget, direction):
    ev = Gdk.Event.new(Gdk.EventType.SCROLL)
    ev.window = widget.get_window()
    ev.direction = direction
    ev.send_event = True
    ev.x = ev.y = 5.0
    widget.event(ev)
    for _ in range(5):
        Gtk.main_iteration_do(False)


win = Gtk.Window()
box = Gtk.Box()
combo = Gtk.ComboBoxText()
for i, n in enumerate(("System default", "Headphones mic", "Digital mic")):
    combo.append(str(i), n)
combo.set_active(0)
spin = Gtk.SpinButton.new_with_range(0, 30, 1)
spin.set_value(5)
box.add(combo)
box.add(spin)
win.add(box)
win.show_all()
for _ in range(20):
    Gtk.main_iteration_do(False)

wheel(combo, Gdk.ScrollDirection.DOWN)
wheel(spin, Gdk.ScrollDirection.UP)
assert combo.get_active() != 0 or spin.get_value() != 5, "control failed: GTK ignored the wheel even when unlocked"

combo.set_active(0)
spin.set_value(5)
_lock_scroll(win)
for _ in range(3):
    wheel(combo, Gdk.ScrollDirection.DOWN)
    wheel(spin, Gdk.ScrollDirection.UP)
assert combo.get_active() == 0 and spin.get_value() == 5, (combo.get_active(), spin.get_value())
print("OK")
