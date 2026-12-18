"""Read-aloud player: a floating window that speaks text like an audiobook.

Audio: GStreamer appsrc → scaletempo → speakers. scaletempo changes speed without changing
the pitch (0.5x–2.5x), seeks are exact, and the appsrc streams from the Narration buffer
while later sentences are still being synthesised.

Window: like Bolo's pop-up, an override-redirect window: it floats on top and clicking it
never takes the keyboard from the app you are reading in. Drag it by its top row.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gst", "1.0")
from gi.repository import Gdk, GLib, Gst, Gtk, Pango  # noqa: E402

from .speech import SPEEDS, SR, KokoroVoice, Narration, make_voice, FakeVoice, OFFLINE_FOR, VOICES  # noqa: E402

Gst.init(None)

CHUNK = SR // 10            # samples pushed per buffer (0.1 s)
RESUME_AFTER = 1.5          # seconds of audio ready before playback resumes after running dry
SKIP = 5.0                  # the ⏪ / ⏩ buttons
RELEASE_AFTER = 3.0         # seconds paused before the audio device is let go


class Player:
    """Playback engine. All public methods run on the GTK main thread."""

    def __init__(self, on_change=None):
        self.on_change = on_change or (lambda: None)
        self.narr = None
        self.speed = 1.0
        self.state = "idle"         # idle | loading | playing | paused | ended | error
        self.want_play = False      # user intent: True while "playing" (incl. waiting for audio)
        self.read_pos = 0           # next sample the appsrc will be given
        self.starving = False
        self.pending_seek = None    # seconds, for a seek beyond the audio that is ready
        sink = os.environ.get("BOLO_TTS_SINK", "autoaudiosink")
        caps = f"audio/x-raw,format=S16LE,rate={SR},channels=1,layout=interleaved"
        self.pipe = Gst.parse_launch(
            f"appsrc name=src format=time stream-type=seekable is-live=false caps={caps} "
            "max-bytes=96000 block=false ! audioconvert ! scaletempo ! audioconvert ! audioresample ! "
            f"volume name=vol ! {sink}")
        self.src = self.pipe.get_by_name("src")
        if os.environ.get("BOLO_TTS_VOLUME"):          # tests: real speakers, silent
            self.pipe.get_by_name("vol").set_property("volume", float(os.environ["BOLO_TTS_VOLUME"]))
        self.src.connect("need-data", self._need_data)
        self.src.connect("seek-data", self._seek_data)
        bus = self.pipe.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_message)
        self._seek_after_preroll = None
        # While paused or finished the pipeline is shut (NULL) so the speakers or Bluetooth
        # earbuds are free: an open, starving stream can wedge a Bluetooth link so other apps
        # (YouTube) stay silent until the earbuds are reconnected.
        self.released = False
        self._release_timer = None

    # -------------------------------------------------- audio device
    def _schedule_release(self, delay):
        self._cancel_release()
        self._release_timer = GLib.timeout_add(int(delay * 1000), self._release)

    def _cancel_release(self):
        if self._release_timer:
            GLib.source_remove(self._release_timer)
            self._release_timer = None

    def _release(self):
        self._release_timer = None
        if self.narr is not None and not self.released and not self.want_play \
                and self.state in ("paused", "ended", "error") and self.pending_seek is None:
            if self.state != "ended":
                self._last_pos = self.position()
            self.pipe.set_state(Gst.State.NULL)
            self.released = True
        return False

    def _reacquire(self, seconds):
        """Reopens the audio device and starts playing from `seconds`."""
        self._cancel_release()
        self.released, self.starving = False, False
        self._last_pos = seconds
        self._seek_after_preroll = seconds
        self.state = "loading"
        self.pipe.set_state(Gst.State.PAUSED)

    # -------------------------------------------------- loading
    def load(self, narration):
        self.stop()
        self.narr = narration
        self.read_pos, self.starving, self.pending_seek, self._last_pos = 0, False, None, 0.0
        self.released = False
        self.state, self.want_play = "loading", True
        self._seek_after_preroll = 0.0
        self.pipe.set_state(Gst.State.PAUSED)
        self.on_change()

    def stop(self):
        if self.narr:
            self.narr.cancel()
        self._cancel_release()
        self.pipe.set_state(Gst.State.NULL)
        self.released = False
        self.narr = None
        self.state, self.want_play = "idle", False
        self.on_change()

    # -------------------------------------------------- feeding (streaming thread)
    def _push(self):
        """Gives the appsrc the next chunk. Returns False when nothing was ready."""
        n = self.narr
        if n is None:
            return False
        data = n.read(self.read_pos, CHUNK)
        if not data:
            if n.done:
                self.src.emit("end-of-stream")
                return True
            return False
        samples = len(data) // 2
        buf = Gst.Buffer.new_wrapped(data)
        buf.pts = self.read_pos * Gst.SECOND // SR
        buf.duration = samples * Gst.SECOND // SR
        self.read_pos += samples
        self.src.emit("push-buffer", buf)
        return True

    def _need_data(self, _src, _length):
        if not self._push():
            if not self.starving:
                self.starving = True
                GLib.idle_add(self._ran_dry)

    def _seek_data(self, _src, offset):
        self.read_pos = int(offset * SR // Gst.SECOND)
        self.starving = False
        return True

    def _ran_dry(self):
        """The voice is slower than playback (offline voice at high speed): wait for audio."""
        if self.starving and self.state == "playing" and self.narr and not self.narr.done:
            self.pipe.set_state(Gst.State.PAUSED)
            self.state = "loading"
            self.on_change()
        return False

    def progress(self):
        """Called on the main thread whenever the narration has more audio."""
        n = self.narr
        if n is None:
            return
        if n.error and not n.samples:
            self.state, self.want_play = "error", False
            self.pipe.set_state(Gst.State.NULL)
            self.on_change()
            return
        if self.pending_seek is not None and (n.seconds_ready() > self.pending_seek or n.done):
            t, self.pending_seek = self.pending_seek, None
            self.seek(t)
            return
        if self.starving:
            ahead = (n.samples - self.read_pos) / SR
            if ahead >= RESUME_AFTER * self.speed or n.done or (self.read_pos == 0 and n.samples):
                self.starving = False
                self._push()
                if self.want_play and self.state == "loading" and self._seek_after_preroll is None:
                    self.pipe.set_state(Gst.State.PLAYING)
                    self.state = "playing"
        self.on_change()

    # -------------------------------------------------- bus
    def _on_message(self, _bus, msg):
        t = msg.type
        if t == Gst.MessageType.ASYNC_DONE and self._seek_after_preroll is not None:
            pos, self._seek_after_preroll = self._seek_after_preroll, None
            self._do_seek(pos)
            if self.want_play:
                self.pipe.set_state(Gst.State.PLAYING)
                self.state = "playing"
            else:
                self.state = "paused"
            self.on_change()
        elif t == Gst.MessageType.EOS:
            self.state, self.want_play = "ended", False
            self._schedule_release(0.2)               # let go of the speakers / earbuds
            self.on_change()
        elif t == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            print("player error:", err.message, dbg, flush=True)
            self.state, self.want_play = "error", False
            self._schedule_release(0)
            self.on_change()

    # -------------------------------------------------- controls
    def position(self):
        """Where playback is, in seconds of audio (at 1x)."""
        if self.narr is None:
            return 0.0
        if self.state == "ended":
            return self.narr.seconds_ready()
        if self.pending_seek is not None:
            return self.pending_seek
        if self.released:
            return getattr(self, "_last_pos", 0.0)
        ok, pos = self.pipe.query_position(Gst.Format.TIME)
        if ok and pos >= 0 and self._seek_after_preroll is None:
            self._last_pos = pos / Gst.SECOND
        return getattr(self, "_last_pos", 0.0)

    def duration(self):
        return self.narr.estimate_total() if self.narr else 0.0

    def play(self):
        if self.narr is None:
            return
        if self.state == "ended":
            self.want_play = True
            self.seek(0)
            return
        self.want_play = True
        if self.released:
            self._reacquire(self._last_pos)
            self.on_change()
            return
        self._cancel_release()
        if self.state in ("paused", "loading"):
            if not self.starving and self._seek_after_preroll is None:
                self.pipe.set_state(Gst.State.PLAYING)
                self.state = "playing"
        self.on_change()

    def pause(self):
        if self.narr is None:
            return
        self.want_play = False
        if self.state in ("playing", "loading") and not self.released:
            self.pipe.set_state(Gst.State.PAUSED)
            self.state = "paused"
        if self.state == "paused":
            self._schedule_release(RELEASE_AFTER)
        self.on_change()

    def toggle(self):
        self.pause() if self.want_play else self.play()

    def _do_seek(self, seconds):
        self.pipe.seek(self.speed, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                       Gst.SeekType.SET, int(seconds * Gst.SECOND), Gst.SeekType.NONE, -1)

    def seek(self, seconds):
        n = self.narr
        if n is None:
            return
        seconds = max(0.0, seconds)
        ready = n.seconds_ready()
        if seconds >= ready:
            if n.done:
                seconds = max(0.0, ready - 0.05)
            else:
                # not synthesised yet: go there as soon as it is
                self.pending_seek = seconds
                self.state = "loading"
                self._cancel_release()
                self.released = False
                self.pipe.set_state(Gst.State.PAUSED)
                self.on_change()
                return
        self.pending_seek = None
        self.starving = False
        self._last_pos = seconds
        if self._seek_after_preroll is not None:      # still starting: seek once it can
            self._seek_after_preroll = seconds
        elif self.released:                           # device let go: reopen only to play
            if self.want_play:
                self._reacquire(seconds)
            else:
                self.state = "paused"
        else:
            self._do_seek(seconds)                    # a flushing seek also clears an EOS
            if self.want_play:
                self.pipe.set_state(Gst.State.PLAYING)
                self.state = "playing"
            else:
                self.state = "paused"
        self.on_change()

    def skip(self, delta):
        if self.state == "ended":
            self.want_play = True      # ⟲ after the end replays the last seconds
        self.seek(self.position() + delta)

    def set_speed(self, speed):
        self.speed = max(SPEEDS[0], min(SPEEDS[-1], round(speed, 2)))
        if self.narr and self.state not in ("idle", "error") and self._seek_after_preroll is None \
                and self.pending_seek is None and not self.released:
            if self.state == "ended":
                pass                                  # the next play() seeks with the new speed
            else:
                self._do_seek(self.position())
        self.on_change()

    def step_speed(self, direction):
        bigger = [s for s in SPEEDS if s > self.speed + 1e-6]
        smaller = [s for s in SPEEDS if s < self.speed - 1e-6]
        if direction > 0 and bigger:
            self.set_speed(bigger[0])
        elif direction < 0 and smaller:
            self.set_speed(smaller[-1])

    def sentence(self):
        return self.narr.sentence_at(int(self.position() * SR)) if self.narr else 0


# ====================================================================== window

CSS = b"""
#bolo-reader { background: transparent; }
#rcard {
  background-color: rgba(22, 22, 28, 0.97);
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.10);
  padding: 10px 14px 12px 14px;
}
#rtitle { color: #f4f4f6; font-weight: 600; font-size: 13px; }
#rtime { color: rgba(255,255,255,0.60); font-size: 12px; font-feature-settings: "tnum"; }
#rnote { color: #ffb224; font-size: 11px; }
#rtext, #rtext text { background-color: transparent; color: rgba(255,255,255,0.72); font-size: 14px; }
#rscroll, #rscroll viewport { background: transparent; border: none; }
#rscroll scrollbar { background: transparent; border: none; }
#rscroll scrollbar slider { background-color: rgba(255,255,255,0.30); min-width: 4px; border-radius: 4px; }
#rspeed { color: #ffffff; font-weight: 700; font-size: 13px; min-width: 46px; font-feature-settings: "tnum"; }
scale#rseek trough { min-height: 4px; border-radius: 2px; background-color: rgba(255,255,255,0.16); border: none; }
scale#rseek highlight { background-color: #e5484d; border-radius: 2px; border: none; }
scale#rseek fill { background-color: rgba(255,255,255,0.28); border-radius: 2px; border: none; }
scale#rseek slider { min-width: 12px; min-height: 12px; border-radius: 6px; background-color: #fff;
  border: none; box-shadow: none; background-image: none; margin: -5px; }
button.rbtn {
  min-width: 34px; min-height: 30px; padding: 0 6px; border-radius: 15px;
  border: none; box-shadow: none; background-image: none;
  background-color: rgba(255,255,255,0.10); color: #fff; font-size: 13px; font-weight: 700;
}
button.rbtn:hover { background-color: rgba(255,255,255,0.20); }
button.rplay { min-width: 44px; min-height: 36px; border-radius: 18px; background-color: #e5484d; font-size: 16px; }
button.rplay:hover { background-color: #f2555a; }
#rgrip { color: rgba(255,255,255,0.35); font-size: 12px; }
"""

WIDTH = 520
TEXT_H = 150


def fmt(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


class Reader:
    """The floating read-aloud window, plus the logic that starts a reading."""

    def __init__(self, cfg, save_option, clip_get):
        self.cfg, self.save_option, self.clip_get = cfg, save_option, clip_get
        self.player = Player(on_change=self._schedule_refresh)
        self.player.speed = float(cfg.get("read_speed", 2.0))
        self.text_source = ""
        self._refresh_id = None
        self._last_sentence = -1
        self._dragging_seek = False
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._build()
        GLib.timeout_add(200, self._tick)

    # -------------------------------------------------- UI
    def _btn(self, label, tip, cb, extra=None):
        b = Gtk.Button(label=label)
        ctx = b.get_style_context()
        ctx.add_class("rbtn")
        if extra:
            ctx.add_class(extra)
        b.set_tooltip_text(tip)
        b.set_can_focus(False)
        b.connect("clicked", lambda *_: cb())
        return b

    def _build(self):
        self.win = w = Gtk.Window(type=Gtk.WindowType.POPUP)
        w.set_name("bolo-reader")
        w.set_title("Janeman AI read aloud")
        w.set_wmclass("bolo-reader", "Bolo-reader")
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.set_app_paintable(True)
        w.set_keep_above(True)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.set_name("rcard")
        card.set_size_request(WIDTH, -1)
        w.add(card)

        # top row: drag handle, title, time, close
        top = Gtk.Box(spacing=8)
        self.grip = Gtk.EventBox()
        self.grip.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                             | Gdk.EventMask.POINTER_MOTION_MASK)
        gbox = Gtk.Box(spacing=8)
        grip_lbl = Gtk.Label(label="⠿")
        grip_lbl.set_name("rgrip")
        gbox.pack_start(grip_lbl, False, False, 0)
        self.title = Gtk.Label(label="Read aloud", xalign=0)
        self.title.set_name("rtitle")
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        gbox.pack_start(self.title, True, True, 0)
        self.grip.add(gbox)
        self.grip.connect("button-press-event", self._drag_start)
        self.grip.connect("motion-notify-event", self._drag_move)
        self.grip.connect("button-release-event", self._drag_end)
        self.grip.connect("realize", lambda g: g.get_window().set_cursor(
            Gdk.Cursor.new_from_name(g.get_display(), "grab")))
        top.pack_start(self.grip, True, True, 0)
        self.time = Gtk.Label(label="0:00 / 0:00")
        self.time.set_name("rtime")
        top.pack_start(self.time, False, False, 0)
        self.clip_btn = self._btn("📋", "Read what you copied (Ctrl+C) now", self.read_clipboard)
        top.pack_start(self.clip_btn, False, False, 0)
        self.close_btn = self._btn("✕", "Stop and close", self.close)
        top.pack_start(self.close_btn, False, False, 0)
        card.pack_start(top, False, False, 0)

        # text with the current sentence highlighted; click a sentence to jump there
        self.view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.view.set_name("rtext")
        self.view.set_can_focus(False)
        self.view.set_left_margin(2)
        self.view.set_right_margin(6)
        self.buf = self.view.get_buffer()
        self.tag_now = self.buf.create_tag("now", foreground="#ffffff", background="rgba(229,72,77,0.30)")
        self.tag_done = self.buf.create_tag("done", foreground="rgba(255,255,255,0.45)")
        self.view.connect("button-release-event", self._text_click)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_name("rscroll")
        self.scroll.set_min_content_height(TEXT_H)
        self.scroll.set_max_content_height(TEXT_H)
        self.scroll.add(self.view)
        card.pack_start(self.scroll, False, False, 0)

        self.note = Gtk.Label(xalign=0)
        self.note.set_name("rnote")
        self.note.set_no_show_all(True)
        self.note.set_line_wrap(True)
        card.pack_start(self.note, False, False, 0)

        # seek bar
        self.seekbar = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.1)
        self.seekbar.set_name("rseek")
        self.seekbar.set_draw_value(False)
        self.seekbar.set_can_focus(False)
        self.seekbar.set_restrict_to_fill_level(False)
        self.seekbar.set_show_fill_level(True)
        self.seekbar.connect("button-press-event", lambda *_: setattr(self, "_dragging_seek", True) or False)
        self.seekbar.connect("button-release-event", self._seek_release)
        card.pack_start(self.seekbar, False, False, 0)

        # controls
        row = Gtk.Box(spacing=6)
        self.back_btn = self._btn("⟲ 5", "Back 5 seconds", lambda: self.player.skip(-SKIP))
        self.play_btn = self._btn("⏸", "Play / pause", self.player.toggle, "rplay")
        self.fwd_btn = self._btn("5 ⟳", "Forward 5 seconds", lambda: self.player.skip(SKIP))
        self.prev_btn = self._btn("⏮", "Previous sentence", lambda: self.jump_sentence(-1))
        self.next_btn = self._btn("⏭", "Next sentence", lambda: self.jump_sentence(1))
        row.pack_start(self.prev_btn, False, False, 0)
        row.pack_start(self.back_btn, False, False, 0)
        row.pack_start(self.play_btn, False, False, 0)
        row.pack_start(self.fwd_btn, False, False, 0)
        row.pack_start(self.next_btn, False, False, 0)
        row.pack_start(Gtk.Box(), True, True, 0)
        self.slower_btn = self._btn("−", "Slower (down to 0.5×)", lambda: self.step_speed(-1))
        self.speed_lbl = Gtk.Label(label="1×")
        self.speed_lbl.set_name("rspeed")
        self.faster_btn = self._btn("+", "Faster (up to 2.5×)", lambda: self.step_speed(1))
        row.pack_start(self.slower_btn, False, False, 0)
        row.pack_start(self.speed_lbl, False, False, 0)
        row.pack_start(self.faster_btn, False, False, 0)
        card.pack_start(row, False, False, 0)

        self.drag = None
        self.pos = None

    # -------------------------------------------------- window placement / drag
    def _workarea(self):
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        return mon.get_workarea()

    def _clamp(self, x, y):
        a = self._workarea()
        wdt, hgt = self.win.get_size()
        return (max(a.x, min(int(x), a.x + a.width - wdt)), max(a.y, min(int(y), a.y + a.height - hgt)))

    def _place(self):
        saved = self.cfg.get("reader_pos")
        if saved:
            self.pos = self._clamp(*saved)
        else:
            a = self._workarea()
            _, nat = self.win.get_preferred_size()
            self.pos = (a.x + a.width - WIDTH - 100, a.y + a.height - nat.height - 40)   # clear of the bubble
        self.win.move(*self.pos)

    def _drag_start(self, _w, ev):
        if ev.button == 1:
            self.drag = (ev.x_root, ev.y_root, *(self.pos or self.win.get_position()))
        return True

    def _drag_move(self, _w, ev):
        if not self.drag:
            return False
        rx, ry, x, y = self.drag
        self.pos = self._clamp(x + ev.x_root - rx, y + ev.y_root - ry)
        self.win.move(*self.pos)
        return True

    def _drag_end(self, _w, ev):
        if self.drag and ev.button == 1:
            self.drag = None
            self.save_option("reader_pos", list(self.pos))
        return True

    @property
    def visible(self):
        return self.win.get_visible()

    # -------------------------------------------------- actions
    def _voice(self):
        if os.environ.get("BOLO_TTS_FAKE"):
            return FakeVoice(delay=float(os.environ.get("BOLO_TTS_FAKE_DELAY", "0"))), None
        vid = self.cfg.get("read_voice", "janeman")
        if vid not in VOICES:
            vid = "janeman"
        voice = make_voice(vid)
        if voice.engine == "kokoro" and not KokoroVoice.available():
            return make_voice("janeman"), None
        fallback = make_voice(OFFLINE_FOR[vid]) if vid in OFFLINE_FOR and KokoroVoice.available() else None
        return voice, fallback

    def read(self, text, source="text"):
        """Starts reading `text` from the beginning. Returns a status dict."""
        text = (text or "").strip()
        if not text:
            self.show()
            self._set_note("Nothing to read: copy some text first (Ctrl+C), then press 📋.")
            return {"ok": False, "error": "nothing to read"}
        self.text_source = text
        voice, fallback = self._voice()
        narr = Narration(text, voice, on_progress=lambda: GLib.idle_add(self._progress), fallback=fallback)
        if not narr.sents:
            self.show()
            self._set_note("Nothing speakable in that text.")
            return {"ok": False, "error": "nothing speakable"}
        self.buf.set_text(narr.display)
        self._last_sentence = -1
        self._set_note(None)
        self.title.set_text(f"Read aloud · {self._voice_name(voice)}")
        self.player.load(narr)
        self.show()
        self.scroll.get_vadjustment().set_value(0)
        return {"ok": True, "sentences": len(narr.sents), "chars": len(narr.display)}

    def _voice_name(self, voice):
        if voice.engine == "fake":
            return "test voice"
        for _vid, (eng, name, label, *_o) in VOICES.items():
            if name == voice.voice:
                return label.split(":")[0].split(" (")[0]
        return voice.voice

    def read_clipboard(self):
        text = self.clip_get() or ""
        return self.read(text, "clipboard")

    def toggle_or_read_clipboard(self):
        """The shortcut: the same copied text pauses/resumes, newly copied text starts over."""
        text = (self.clip_get() or "").strip()
        if text and text == self.text_source and self.player.narr is not None \
                and self.player.state not in ("idle", "error"):
            self.show()
            self.player.toggle()
            return {"ok": True, "toggled": True, "state": self.player.state}
        return self.read(text, "clipboard")

    def step_speed(self, direction):
        self.player.step_speed(direction)
        self.save_option("read_speed", self.player.speed)

    def set_speed(self, speed):
        self.player.set_speed(speed)
        self.save_option("read_speed", self.player.speed)

    def jump_sentence(self, delta):
        n = self.player.narr
        if not n:
            return
        cur = self.player.sentence()
        start = n.starts[cur] / SR if cur < len(n.starts) else 0
        if delta < 0 and self.player.position() - start > 1.5:
            target = cur          # like a music player: ⏮ first goes to the start of this sentence
        else:
            target = max(0, min(len(n.sents) - 1, cur + delta))
        self.goto_sentence(target)

    def goto_sentence(self, i):
        n = self.player.narr
        if not n:
            return
        if i < len(n.starts):
            self.player.seek(n.starts[i] / SR + 0.001)
        else:
            # not ready yet: estimate, and the player waits for it
            self.player.seek(n.estimate_total() * n.sents[i].start / max(1, len(n.display)))

    def show(self):
        if not self.win.get_visible():
            self.win.show_all()
            self.note.set_visible(bool(self.note.get_text()))
            self._place()
        self._refresh()

    def close(self):
        self.player.stop()
        KokoroVoice.unload()
        self.win.hide()

    def _set_note(self, text):
        self.note.set_text(text or "")
        self.note.set_visible(bool(text))

    # -------------------------------------------------- events
    def _text_click(self, view, ev):
        if ev.button != 1 or not self.player.narr:
            return False
        bx, by = view.window_to_buffer_coords(Gtk.TextWindowType.TEXT, int(ev.x), int(ev.y))
        ok, it = view.get_iter_at_location(bx, by)
        if not ok:
            return False
        off = it.get_offset()
        for i, s in enumerate(self.player.narr.sents):
            if s.start <= off <= s.end + 1:
                self.goto_sentence(i)
                break
        return False

    def _seek_release(self, scale, _ev):
        self._dragging_seek = False
        self.player.seek(scale.get_value())
        return False

    def _progress(self):
        self.player.progress()
        n = self.player.narr
        if n:
            if n.error and not n.samples:
                self._set_note(f"Could not read it aloud: {n.error}. Check the internet, or pick an "
                               "offline voice in Janeman AI → Read aloud.")
            elif n.error:
                self._set_note(f"Stopped early: {n.error}")
            elif n.notice:
                self._set_note(n.notice)
        return False

    def _schedule_refresh(self):
        if self._refresh_id is None:
            self._refresh_id = GLib.idle_add(self._refresh)

    def _tick(self):
        if self.win.get_visible() and self.player.state in ("playing", "loading"):
            self._refresh()
        return True

    def _refresh(self):
        self._refresh_id = None
        p, n = self.player, self.player.narr
        st = p.state
        self.play_btn.set_label("⏸" if p.want_play and st != "ended" else ("↻" if st == "ended" else "▶"))
        self.speed_lbl.set_text(f"{p.speed:g}×")
        if not n:
            return False
        pos, dur = p.position(), max(p.duration(), 0.1)
        approx = "" if n.done else "~"
        self.time.set_text(f"{fmt(pos)} / {approx}{fmt(dur)}"
                           + ("  ·  loading…" if st == "loading" else ""))
        self.time.set_tooltip_text(f"{approx}{fmt(max(0, dur - pos) / p.speed)} left at {p.speed:g}×")
        adj = self.seekbar.get_adjustment()
        adj.set_upper(dur)
        self.seekbar.set_fill_level(n.seconds_ready())
        if not self._dragging_seek:
            adj.set_value(min(pos, dur))
        cur = p.sentence() if n.starts else 0
        if cur != self._last_sentence and n.sents:
            self._last_sentence = cur
            self.buf.remove_all_tags(self.buf.get_start_iter(), self.buf.get_end_iter())
            s = n.sents[cur]
            a, b = self.buf.get_iter_at_offset(s.start), self.buf.get_iter_at_offset(s.end)
            self.buf.apply_tag(self.tag_done, self.buf.get_start_iter(), a)
            self.buf.apply_tag(self.tag_now, a, b)
            mark = self.buf.create_mark(None, a, True)
            self.view.scroll_to_mark(mark, 0.1, True, 0.0, 0.25)
            self.buf.delete_mark(mark)
        return False

    def _sentence_points(self, n):
        """Screen point inside each of the first sentences (for tests that click on text)."""
        gw = Gtk.Widget.get_window(self.view)
        if not gw:
            return []
        _, ox, oy = gw.get_origin()
        a = self.view.get_allocation()
        vis = self.view.get_visible_rect()
        pts = []
        for s in n.sents[:40]:
            r = self.view.get_iter_location(self.buf.get_iter_at_offset(s.start + 1))
            wx, wy = self.view.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, r.x + 2, r.y + r.height // 2)
            inside = vis.y <= r.y and r.y + r.height <= vis.y + vis.height
            pts.append([ox + a.x + wx, oy + a.y + wy] if inside else None)
        return pts

    # -------------------------------------------------- for tests / `bolo status`
    def status(self):
        p, n = self.player, self.player.narr

        def center(w):
            gw = Gtk.Widget.get_window(w)       # (TextView overrides get_window)
            if not gw or not w.get_visible() or not self.win.get_visible():
                return None
            _, x, y = gw.get_origin()
            a = w.get_allocation()
            return [x + a.x + a.width // 2, y + a.y + a.height // 2]
        return {
            "visible": self.visible, "state": p.state, "playing": p.want_play,
            "speed": p.speed, "position": round(p.position(), 2),
            "duration": round(p.duration(), 2), "ready": round(n.seconds_ready(), 2) if n else 0,
            "done": bool(n and n.done), "sentence": p.sentence() if n else None,
            "sentences": len(n.sents) if n else 0, "error": n.error if n else None,
            "notice": n.notice if n else None, "note": self.note.get_text(),
            "time_label": self.time.get_text(), "speed_label": self.speed_lbl.get_text(),
            "play_label": self.play_btn.get_label(),
            "highlight": (n.sents[self._last_sentence].text(n.display)
                          if n and 0 <= self._last_sentence < len(n.sents) else None),
            "window": list(self.win.get_position()) + list(self.win.get_size()) if self.visible else None,
            "opacity": self.win.get_opacity(),
            "starts": [round(x / SR, 3) for x in n.starts[:60]] if n else [],
            "text_rects": self._sentence_points(n) if n and self.visible else [],
            "buttons": {k: center(b) for k, b in (
                ("play", self.play_btn), ("back", self.back_btn), ("forward", self.fwd_btn),
                ("slower", self.slower_btn), ("faster", self.faster_btn), ("close", self.close_btn),
                ("clipboard", self.clip_btn), ("prev", self.prev_btn), ("next", self.next_btn),
                ("grip", self.grip), ("seekbar", self.seekbar), ("text", self.view))},
        }
