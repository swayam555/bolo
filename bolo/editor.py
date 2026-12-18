"""Edit the text before it is typed. Unlike the pop-up, this window takes the keyboard:
click any word and fix it, then Insert (Ctrl+Enter) closes it, GNOME gives focus back
to the app you were in, and the text is typed there."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

CSS = b"""
#bolo-edit { background-color: rgba(22, 22, 28, 0.98); border-radius: 18px; }
#edit-title { color: #f4f4f6; font-weight: 600; font-size: 13px; }
#edit-hint { color: rgba(255,255,255,0.5); font-size: 11px; }
#edit-text { background-color: transparent; color: #ffffff; font-size: 17px; caret-color: #ff8a3d; }
#edit-text text { background-color: transparent; color: #ffffff; }
#edit-frame { background-color: rgba(255,255,255,0.06); border-radius: 10px; padding: 10px 12px; }
#edit-text text selection { background-color: rgba(255,138,61,0.45); }
#edit-scroll { border: none; background: transparent; }
button.pill { border-radius: 15px; padding: 4px 14px; border: none; box-shadow: none; background-image: none;
  background-color: rgba(255,255,255,0.10); color: #fff; font-weight: 600; }
button.pill:hover { background-color: rgba(255,255,255,0.20); }
button.primary { background-image: linear-gradient(90deg, #ff8a3d, #e5484d); }
button.primary:hover { background-image: linear-gradient(90deg, #ff9a55, #f2555a); }
"""
WIDTH = 760


class Editor:
    def __init__(self):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self.win = w = Gtk.Window(title="Janeman AI: edit")
        w.set_name("bolo-edit")
        w.set_wmclass("bolo-edit", "Bolo-edit")
        w.set_decorated(False)
        w.set_keep_above(True)
        w.set_skip_taskbar_hint(True)
        w.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        w.set_default_size(WIDTH, 220)
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.connect("key-press-event", self._on_key)
        w.connect("delete-event", lambda *_: self._cancel() or True)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                       margin_top=14, margin_bottom=14, margin_start=20, margin_end=16)
        w.add(card)
        top = Gtk.Box(spacing=8)
        title = Gtk.Label(label="Edit, then insert", xalign=0)
        title.set_name("edit-title")
        top.pack_start(title, False, False, 0)
        top.pack_start(Gtk.Box(), True, True, 0)
        self.copied = Gtk.Label(label="Copied")
        self.copied.set_name("edit-hint")
        self.copied.set_no_show_all(True)
        top.pack_start(self.copied, False, False, 0)
        self.cancel_btn = self._button("Cancel", self._cancel)
        self.copy_btn = self._button("Copy", self.copy)
        self.insert_btn = self._button("Insert ⏎", self._insert, primary=True)
        for b in (self.cancel_btn, self.copy_btn, self.insert_btn):
            top.pack_start(b, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=4, right_margin=4)
        self.view.set_name("edit-text")
        self.buf = self.view.get_buffer()
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_name("edit-scroll")
        scroll.set_min_content_height(110)
        scroll.set_max_content_height(360)
        scroll.set_propagate_natural_height(True)
        scroll.add(self.view)
        frame = Gtk.Box()
        frame.set_name("edit-frame")
        frame.pack_start(scroll, True, True, 0)
        card.pack_start(frame, True, True, 0)
        hint = Gtk.Label(xalign=0, label="Ctrl+Enter: insert   ·   Esc: cancel   ·   click any word to fix it")
        hint.set_name("edit-hint")
        card.pack_start(hint, False, False, 0)
        self.on_insert = self.on_cancel = None

    def _button(self, label, cb, primary=False):
        b = Gtk.Button(label=label)
        b.get_style_context().add_class("pill")
        if primary:
            b.get_style_context().add_class("primary")
        b.connect("clicked", lambda *_: cb())
        return b

    @property
    def visible(self):
        return self.win.get_visible()

    def show(self, text, on_insert, on_cancel, word=None, timestamp=0, insert_label="Insert ⏎"):
        """Opens with `text`; the cursor goes to the start of word number `word` (or the end)."""
        self.on_insert, self.on_cancel = on_insert, on_cancel
        self.insert_btn.set_label(insert_label)
        self.buf.set_text(text.strip())
        self.buf.place_cursor(self._word_iter(word))
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        area = mon.get_workarea()
        self.win.show_all()
        _, nat = self.win.get_preferred_size()
        self.win.move(area.x + (area.width - WIDTH) // 2, area.y + area.height - max(nat.height, 220) - 48)
        self.win.present_with_time(timestamp or Gtk.get_current_event_time())
        self.view.grab_focus()
        GLib.idle_add(lambda: self.view.scroll_to_mark(self.buf.get_insert(), 0.1, False, 0, 0) and False)

    def _word_iter(self, word):
        """Iter at the start of the word-th space-separated word (the end if there is none)."""
        import re
        starts = [m.start() for m in re.finditer(r"\S+", self.text())]
        if word is None or word >= len(starts):
            return self.buf.get_end_iter()
        return self.buf.get_iter_at_offset(starts[max(0, word)])

    def text(self):
        return self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), False)

    def copy(self):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.text().strip(), -1)
        self.copied.show()
        GLib.timeout_add(1200, lambda: self.copied.hide() or False)

    def _on_key(self, _w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        if ev.keyval == Gdk.KEY_Escape:
            self._cancel()
            return True
        if ctrl and ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._insert()
            return True
        return False

    def _close(self):
        self.win.hide()
        cbs, self.on_insert, self.on_cancel = (self.on_insert, self.on_cancel), None, None
        return cbs

    def _insert(self):
        text = self.text()
        on_insert, _ = self._close()
        if on_insert:
            # give GNOME a moment to hand focus back to the previous window before typing
            GLib.timeout_add(300, lambda: on_insert(text) and False)

    def _cancel(self):
        _, on_cancel = self._close()
        if on_cancel:
            on_cancel()
