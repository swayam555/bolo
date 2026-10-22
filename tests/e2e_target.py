"""A plain Wayland text window used as the typing target in end-to-end tests.

Writes its state (focus, focus losses, text) to the JSON file given as argv[1].
"""
import json
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

out = sys.argv[1]
state = {"focused": False, "focus_lost": 0, "text": "", "lost_at": []}
w = Gtk.Window(title="bolo-e2e-target")
w.set_default_size(520, 260)
tv = Gtk.TextView()
tv.set_wrap_mode(Gtk.WrapMode.WORD)
w.add(tv)


def dump():
    b = tv.get_buffer()
    state["text"] = b.get_text(b.get_start_iter(), b.get_end_iter(), True)
    with open(out + ".tmp", "w") as f:
        json.dump(state, f)
    import os
    os.replace(out + ".tmp", out)
    return True


def focus_in(*_):
    state["focused"] = True
    dump()


def focus_out(*_):
    state["focused"] = False
    state["focus_lost"] += 1
    import time
    state["lost_at"].append(round(time.time(), 2))
    dump()


def clear(*_):
    tv.get_buffer().set_text("")


w.connect("focus-in-event", focus_in)
w.connect("focus-out-event", focus_out)
w.connect("destroy", Gtk.main_quit)
w.show_all()
w.present()
tv.grab_focus()
GLib.timeout_add(100, dump)
# SIGUSR1 clears the text between test cases
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 10, lambda: clear() or True)
Gtk.main()
