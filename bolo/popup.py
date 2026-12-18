"""The floating pop-up that shows what you are saying (Bolo's Flow Bar).

It is an override-redirect X11 window (run under XWayland), so it floats on
top and never takes keyboard focus away from the app you are typing into.
"""
import math
import re
import time
from collections import deque

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

CSS = b"""
#bolo-bar { background: transparent; }
#card {
  background-color: rgba(22, 22, 28, 0.96);
  border-radius: 18px;
  border: 1px solid rgba(255, 255, 255, 0.10);
  padding: 14px 16px 16px 20px;
}
#status { color: #f4f4f6; font-weight: 600; font-size: 13px; }
#timer { color: rgba(255,255,255,0.55); font-size: 12px; font-feature-settings: "tnum"; }
#text { color: #ffffff; font-size: 17px; }
#textscroll, #textscroll viewport { background: transparent; border: none; }
#textscroll scrollbar { background: transparent; border: none; }
#textscroll scrollbar slider { background-color: rgba(255,255,255,0.35); min-width: 4px; border-radius: 4px; }
#copied { color: #3dd68c; font-size: 12px; font-weight: 600; }
#text.placeholder { color: rgba(255,255,255,0.45); }
#hint { color: rgba(255,255,255,0.45); font-size: 11px; }
.bar { background-color: #f2555a; border-radius: 2px; min-width: 3px; }
#card.thinking .bar, #card.ok .bar, #card.warn .bar, #card.err .bar { background-color: rgba(255,255,255,0.55); }
button.round {
  min-width: 30px; min-height: 30px; padding: 0; border-radius: 15px;
  border: none; box-shadow: none; background-image: none;
  background-color: rgba(255,255,255,0.10); color: #fff; font-size: 14px; font-weight: 700;
}
button.round:hover { background-color: rgba(255,255,255,0.20); }
button.done { background-color: #e5484d; }
button.done:hover { background-color: #f2555a; }
#card.ok #status { color: #3dd68c; }
#card.warn #status { color: #ffb224; }
#card.err #status { color: #ff6369; }
"""

WIDTH = 760
BARS = 14
MAX_TEXT_H = 330
MIN_TEXT_H = 64
PLACEHOLDER = "Speak now…"


class Popup:
    def __init__(self, on_done, on_cancel, on_edit=None, on_undo=None):
        self.on_done, self.on_cancel = on_done, on_cancel
        self.on_undo = on_undo or (lambda: None)
        self.on_edit = on_edit or (lambda word=None: None)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.win = w = Gtk.Window(type=Gtk.WindowType.POPUP)
        w.set_name("bolo-bar")
        w.set_title("Janeman AI")
        w.set_wmclass("bolo-bar", "Bolo-bar")
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.set_app_paintable(True)
        w.set_keep_above(True)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)
        w.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        w.connect("enter-notify-event", self._on_enter)
        w.connect("leave-notify-event", self._on_leave)
        self.hovered = False

        self.card = card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_name("card")
        card.set_size_request(WIDTH, -1)
        w.add(card)

        top = Gtk.Box(spacing=10)
        # Level meter made of plain widgets (no cairo / python3-gi-cairo needed).
        self.levels = deque([0.0] * BARS, maxlen=BARS)
        self.meter = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        self.meter.set_size_request(BARS * 5, 26)
        self.bars = []
        for _ in range(BARS):
            b = Gtk.Box(valign=Gtk.Align.CENTER)
            b.get_style_context().add_class("bar")
            b.set_size_request(3, 3)
            self.meter.pack_start(b, False, False, 0)
            self.bars.append(b)
        top.pack_start(self.meter, False, False, 0)
        self.status = Gtk.Label(label="Listening", xalign=0)
        self.status.set_name("status")
        top.pack_start(self.status, False, False, 0)
        self.timer = Gtk.Label(label="0:00", xalign=0)
        self.timer.set_name("timer")
        top.pack_start(self.timer, False, False, 0)
        top.pack_start(Gtk.Box(), True, True, 0)
        self.copied = Gtk.Label(label="Copied")
        self.copied.set_name("copied")
        self.copied.set_no_show_all(True)
        top.pack_start(self.copied, False, False, 0)
        self.copy_btn = self._button("⧉", "Copy the text", lambda *_: self.copy())
        top.pack_start(self.copy_btn, False, False, 0)
        self.undo_btn = self._button("↶", "Undo: erase what was just typed", lambda *_: self.on_undo())
        self.undo_btn.set_no_show_all(True)
        top.pack_start(self.undo_btn, False, False, 0)
        self.edit_btn = self._button("✎", "Edit the text before it is typed (or click any word)",
                                     lambda *_: self.on_edit(None))
        top.pack_start(self.edit_btn, False, False, 0)
        self.cancel_btn = self._button("✕", "Cancel (nothing is typed)", lambda *_: self._close_or_cancel())
        self.done_btn = self._button("✓", "Done: type it", lambda *_: self.on_done(), "done")
        top.pack_start(self.cancel_btn, False, False, 0)
        top.pack_start(self.done_btn, False, False, 0)
        card.pack_start(top, False, False, 0)

        self.text = Gtk.Label(xalign=0, yalign=0)
        self.text.set_name("text")
        self.text.set_line_wrap(True)
        self.text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.text.set_max_width_chars(90)
        self.text.set_selectable(False)
        # Scrollable: grows up to MAX_TEXT_H, then scrolls. Follows the newest words
        # unless you have scrolled up to read something.
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_name("textscroll")
        self.scroll.set_propagate_natural_height(True)
        self.scroll.set_max_content_height(MAX_TEXT_H)
        self.scroll.set_min_content_height(MIN_TEXT_H)
        # clicking a word opens the editor with the cursor on that word
        self.text_box = Gtk.EventBox()
        self.text_box.add(self.text)
        self.text_box.connect("button-press-event", self._on_text_click)
        self.scroll.add(self.text_box)
        self.follow = True
        adj = self.scroll.get_vadjustment()
        adj.connect("value-changed", self._on_scrolled)
        adj.connect("changed", self._on_content_changed)
        card.pack_start(self.scroll, False, False, 0)

        self.hint = Gtk.Label(xalign=0)
        self.hint.set_name("hint")
        card.pack_start(self.hint, False, False, 0)

        self.started = None
        self.hide_id = None
        self.anim_id = None
        self.listening = False
        self.text_value = ""
        self.result_shown = False

    # scrolling / copy / hover
    def _on_scrolled(self, adj):
        self.follow = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 4

    def _on_content_changed(self, adj):
        if self.follow:
            adj.set_value(adj.get_upper() - adj.get_page_size())

    def copy(self):
        if not self.text_value:
            return
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.text_value.strip(), -1)
        self.copied.show()
        GLib.timeout_add(1200, lambda: self.copied.hide() or False)

    def word_at(self, x, y):
        """Index of the space-separated word under (x, y) in the text, or None."""
        if not self.text_value:
            return None
        layout = self.text.get_layout()
        ox, oy = self.text.get_layout_offsets()
        _inside, idx, _trail = layout.xy_to_index(int((x - ox) * Pango.SCALE), int((y - oy) * Pango.SCALE))
        chars = len(self.text.get_text().encode()[:idx].decode(errors="ignore"))
        word = len(re.findall(r"\S+", self.text_value[:chars]))
        if chars and not self.text_value[chars - 1].isspace():
            word -= 1
        return max(0, word)

    def word_centers(self):
        """Screen positions of the words shown (for tests and `bolo status`)."""
        gw = self.text_box.get_window()
        if not gw or not self.text_value or not self.win.get_visible():
            return []
        _, wx, wy = gw.get_origin()
        layout = self.text.get_layout()
        ox, oy = self.text.get_layout_offsets()
        shown = self.text.get_text()
        out = []
        for m in re.finditer(r"\S+", shown):
            mid = len(shown[:(m.start() + m.end()) // 2].encode())
            r = layout.index_to_pos(mid)
            out.append([wx + ox + r.x // Pango.SCALE, wy + oy + (r.y + r.height // 2) // Pango.SCALE])
        return out[:40]

    def _on_text_click(self, _box, ev):
        if ev.button == 1 and self.text_value:
            self.on_edit(self.word_at(ev.x, ev.y))
        return True

    def _close_or_cancel(self):
        if self.listening:
            self.on_cancel()
        else:
            self.hide()

    def _on_enter(self, _w, ev):
        if ev.detail != Gdk.NotifyType.INFERIOR:
            self.hovered = True
            self._cancel_hide()

    def _on_leave(self, _w, ev):
        if ev.detail == Gdk.NotifyType.INFERIOR:
            return
        self.hovered = False
        if not self.listening and self.win.get_visible() and self.result_shown:
            self._cancel_hide()
            self.hide_id = GLib.timeout_add(1500, self.hide)

    def _button(self, label, tip, cb, extra=None):
        b = Gtk.Button(label=label)
        b.get_style_context().add_class("round")
        if extra:
            b.get_style_context().add_class(extra)
        b.set_tooltip_text(tip)
        b.set_can_focus(False)
        b.connect("clicked", cb)
        return b

    def _place(self):
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        area = mon.get_workarea()
        _, nat = self.win.get_preferred_size()
        h = max(nat.height, 90)
        self.win.move(area.x + (area.width - WIDTH) // 2, area.y + area.height - h - 48)

    def _set_class(self, cls):
        ctx = self.card.get_style_context()
        for c in ("ok", "warn", "err", "thinking"):
            ctx.remove_class(c)
        if cls:
            ctx.add_class(cls)

    def _cancel_hide(self):
        if self.hide_id:
            GLib.source_remove(self.hide_id)
            self.hide_id = None

    # states
    def show_listening(self, hint=""):
        self._cancel_hide()
        self.result_shown = False
        self.follow = True
        self.cancel_btn.set_tooltip_text("Cancel (nothing is typed)")
        self._set_class(None)
        self.listening = True
        self.started = time.monotonic()
        self.levels.extend([0.0] * self.levels.maxlen)
        self.status.set_text("Listening")
        self.timer.set_text("0:00")
        self.timer.show()
        self.set_text("")
        self.hint.set_text(hint)
        self.hint.set_visible(bool(hint))
        self.cancel_btn.show()
        self.undo_btn.hide()
        self.done_btn.show()
        self.done_btn.set_sensitive(True)
        self.win.show_all()
        self.hint.set_visible(bool(hint))
        self._place()
        if not self.anim_id:
            self.anim_id = GLib.timeout_add(50, self._tick)

    def show_finishing(self):
        self.listening = False
        self._set_class("thinking")
        self.status.set_text("Writing…")
        self.done_btn.set_sensitive(False)

    def show_result(self, title, body="", cls="ok", hide_after=1.4, undo=False):
        self.listening = False
        self.undo_btn.set_visible(undo)
        self._set_class(cls)
        self.status.set_text(title)
        self.timer.hide()
        self.done_btn.hide()
        # ✕ now just closes; copy stays available while the result is shown
        self.cancel_btn.set_tooltip_text("Close")
        self.cancel_btn.show()
        if body is not None:
            self.set_text(body)
        self.copy_btn.set_visible(bool(self.text_value))
        self.result_shown = True
        self.win.show()
        self._place()
        self._cancel_hide()
        if not self.hovered:
            self.hide_id = GLib.timeout_add(int(hide_after * 1000), self.hide)

    def hide(self):
        self.hide_id = None
        self.listening = False
        self.result_shown = False
        self.hovered = False
        if self.anim_id:
            GLib.source_remove(self.anim_id)
            self.anim_id = None
        self.win.hide()
        return False

    def set_text(self, text):
        self.text_value = text
        ctx = self.text.get_style_context()
        self.copy_btn.set_sensitive(bool(text))
        if text:
            ctx.remove_class("placeholder")
            self.text.set_text(text)
        else:
            ctx.add_class("placeholder")
            self.text.set_text(PLACEHOLDER)
        if self.win.get_visible():
            self._place()

    def push_level(self, rms):
        self.levels.append(min(1.0, math.sqrt(max(rms, 0.0) * 12)))

    def _tick(self):
        if self.listening and self.started is not None:
            s = int(time.monotonic() - self.started)
            self.timer.set_text(f"{s // 60}:{s % 60:02d}")
        self._draw_meter()
        return True

    def _draw_meter(self):
        t = time.monotonic()
        for i, (bar, lv) in enumerate(zip(self.bars, self.levels)):
            if not self.listening:
                lv = 0.3 + 0.25 * math.sin(t * 7 + i * 0.7)  # "writing" shimmer
            bar.set_size_request(3, max(3, int(lv * 24)))
