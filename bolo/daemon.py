"""The background app: listens on a Unix socket for toggle/start/stop/cancel/hub."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import cloud, sounds  # noqa: E402
from .audio import Recorder  # noqa: E402
from .config import Config, socket_path  # noqa: E402
from .engine import StreamingSession, Transcriber, warm_up  # noqa: E402
from .formatter import format_text  # noqa: E402
from .inject import Inserter  # noqa: E402
from .store import Store  # noqa: E402


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


class App:
    def __init__(self):
        self.cfg = Config()
        self.store = Store()
        self.inserter = Inserter(self._clip_get, self._clip_set)
        self.state = "idle"          # idle | listening | finishing
        self.partial = ""
        self.last = {}
        self._hidden, self._hidden_timer = None, None   # windows made transparent for a screenshot
        self.typed = None            # (text, raw, time, pressed_enter) of the last dictation typed
        self.session = None
        self.recorder = None
        self.cloud = None
        self.reload_entries()
        log("loading model", self.cfg["model"])
        self.t = Transcriber(self.cfg["model"], self.cfg["cpu_threads"], self.cfg["english_model"],
                             self.cfg["hindi_model"])
        log("English model:", self.cfg["english_model"] if self.t.english else "off",
            "| Hindi model:", self.cfg["hindi_model"] if self.t.hindi else "off")
        log(f"model ready, warm-up {warm_up(self.t):.2f}s, typing backend: {self.inserter.backend}")
        from .hub import Hub
        from .popup import Popup
        self.popup = Popup(on_done=self.stop, on_cancel=self.cancel, on_edit=self.edit,
                           on_undo=lambda: threading.Thread(target=self.undo, daemon=True).start())
        from .editor import Editor
        self.editor = Editor()
        self.edit_after, self.edit_word = False, None
        from .bubble import Bubble
        self.reader = None           # the read-aloud player, made on first use
        self.bubble = Bubble(on_tap=self.toggle, on_menu=self.bubble_menu,
                             on_moved=lambda pos: self.set_option("bubble_pos", pos),
                             pos=self.cfg["bubble_pos"])
        if self.cfg["bubble"]:
            self.bubble.show()
        self.hub = None
        self.Hub = Hub
        self._serve()

    # clipboard through GTK (this process owns it), always on the main thread
    def _on_main(self, fn, timeout=3):
        if threading.current_thread() is threading.main_thread():
            return fn()
        box, done = {}, threading.Event()

        def run():
            try:
                box["r"] = fn()
            finally:
                done.set()
            return False
        GLib.idle_add(run)
        done.wait(timeout)
        return box.get("r")

    def _clip_get(self):
        from gi.repository import Gdk
        return self._on_main(lambda: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text())

    def _clip_set(self, text):
        from gi.repository import Gdk
        if isinstance(text, bytes):
            text = text.decode(errors="replace")
        self._on_main(lambda: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1))

    # settings / entries
    def set_option(self, key, value):
        self.cfg[key] = value
        self.cfg.save()
        if key == "hindi_model" and hasattr(self, "t"):
            threading.Thread(target=self.t.set_hindi, args=(value,), daemon=True).start()
        if key == "english_model" and hasattr(self, "t"):
            threading.Thread(target=self.t.set_english, args=(value,), daemon=True).start()
        if key == "builtin_terms" and hasattr(self, "store"):
            self.reload_entries()
        if key == "bubble" and hasattr(self, "bubble"):
            self.bubble.show() if value else self.bubble.hide()

    def reload_entries(self):
        self.dictionary = self.store.entries(False)
        self.snippets = self.store.entries(True)
        words = [e["phrase"] for e in self.dictionary if not e["replacement"]]
        words += [e["replacement"] for e in self.dictionary if e["replacement"]]
        from .vocab import PACK_TERMS, terms_for_prompt
        self.hotwords = terms_for_prompt(self.dictionary, 250, self.cfg.get("builtin_terms", True))
        self.words = words + (PACK_TERMS if self.cfg.get("builtin_terms", True) else [])

    def online(self):
        """The online engine for this dictation, or None (off, no key, or paused after an error)."""
        if not self.cfg["online"]:
            return None
        gemini = self.cfg["online_engine"] == "gemini"
        key = cloud.load_gemini_key() if gemini else cloud.load_key()
        if not key:
            return None
        cls = cloud.Gemini if gemini else cloud.Cloud
        if self.cloud is None or self.cloud.key != key or type(self.cloud) is not cls:
            self.cloud = cls(key)
        return self.cloud if self.cloud.available else None

    def list_mics(self):
        try:
            out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5).stdout
            mics = []
            for o in json.loads(out):
                props = (o.get("info") or {}).get("props") or {}
                if props.get("media.class") == "Audio/Source":
                    mics.append((props.get("node.name"), props.get("node.description") or props.get("node.name")))
            return mics
        except Exception:
            return []

    # dictation
    def toggle(self):
        if self.state == "idle":
            self.start()
        elif self.state == "listening":
            self.stop()

    def start(self):
        if self.state != "idle" or self.editor.visible:
            return
        self.cfg.load()
        self.edit_after, self.edit_word = bool(self.cfg["edit_before_typing"]), None
        self.state = "listening"
        self.partial = ""
        self.started = time.monotonic()
        self.session = StreamingSession(self.t, on_partial=self._on_partial, hotwords=self.hotwords,
                                        live=self.cfg["live_preview"],
                                        ignore_background=self.cfg["ignore_background"],
                                        cloud=self.online(), words=self.words)
        self.recorder = Recorder(self._on_audio, self.cfg["mic"])
        if self.cfg["sounds"]:
            # like Handy: the chime finishes before the mic opens, so it can't be heard as "huh"
            sounds.play("start")
            rec = self.recorder
            GLib.timeout_add(250, lambda: (self.recorder is rec and self.state == "listening"
                                           and rec.start()) and False)
        else:
            self.recorder.start()
        self.popup.show_listening()
        self.bubble.set_state("listening")
        GLib.timeout_add(200, self._watch)
        log("listening")

    def _on_audio(self, chunk, rms):
        if self.session:
            self.session.feed(chunk)
        GLib.idle_add(self.popup.push_level, rms)

    def _on_partial(self, text):
        self.partial = text
        GLib.idle_add(self._show_partial, text)

    def _show_partial(self, text):
        if self.state == "listening":
            # same spelling/style rules as the final text, so the preview doesn't "jump"
            self.popup.set_text(format_text(text, self.cfg, self.dictionary).text)

    def _watch(self):
        if self.state != "listening":
            return False
        rec = self.recorder
        if rec.error:
            self._abort(rec.error)
            return False
        if time.monotonic() - self.started > self.cfg["max_minutes"] * 60:
            self.stop()
            return False
        quiet = self.cfg["auto_stop_silence"]
        m = rec.meter
        if quiet and m.heard_speech and m.last_speech and time.monotonic() - m.last_speech > quiet:
            log("auto-stop after silence")
            self.stop()
            return False
        return True

    STEALTH_FAILSAFE = 300   # seconds: Bolo's windows always come back, even if the caller dies

    def stealth(self, on):
        """Hide (on) or show (off) Bolo's own windows so a screenshot taken now leaves them out.
        Windows are made fully transparent, not hidden, so nothing moves or loses its state."""
        if not on:
            return self._unhide()
        if not self.cfg["hide_in_screenshots"]:
            return {"ok": True, "hidden": 0}
        if self._hidden is None:
            wins = [self.bubble.win, self.popup.win, self.editor.win, self.hub.win if self.hub else None,
                    self.reader.win if self.reader else None]
            self._hidden = [w for w in wins if w is not None and w.get_visible()]
            for w in self._hidden:
                w.set_opacity(0.0)
        if self._hidden_timer:
            GLib.source_remove(self._hidden_timer)
        self._hidden_timer = GLib.timeout_add_seconds(self.STEALTH_FAILSAFE, self._unhide)
        return {"ok": True, "hidden": len(self._hidden)}

    def _unhide(self):
        for w in self._hidden or []:
            w.set_opacity(1.0)
        self._hidden = None
        if self._hidden_timer:
            GLib.source_remove(self._hidden_timer)
            self._hidden_timer = None
        return {"ok": True, "hidden": 0}

    UNDO_WINDOW = 300   # seconds: after this the cursor has probably moved on

    def undo(self, to_raw=False):
        """Erase the last dictation (BackSpace per typed character), or with to_raw swap it for
        what the recogniser heard before Bolo's clean-up. Same as TypeWhisper's Undo Last
        Dictation / Restore Raw Transcript. Refuses when the dictation is old or ended in Enter."""
        if self.state != "idle" or not self.typed:
            return {"ok": False, "error": "nothing to undo"}
        text, raw, when, entered = self.typed
        if time.time() - when > self.UNDO_WINDOW:
            return {"ok": False, "error": "the last dictation is too old to undo safely"}
        if entered:
            return {"ok": False, "error": "that dictation pressed Enter; it can't be undone"}
        if not self.inserter.erase(len(text)):
            return {"ok": False, "error": "this typing backend can't erase"}
        self.typed = None
        if to_raw and raw.strip():
            self.inserter.insert(raw.strip() + (" " if text.endswith(" ") else ""), self.cfg["insert_mode"], False)
        GLib.idle_add(self.popup.show_result, "Undone ✓" if not to_raw else "Raw text restored ✓", "", "ok", 2)
        return {"ok": True}

    def edit(self, word=None):
        """✎ or a click on a word: while dictating, stop and open the editor instead of
        typing; after a result, open that text in the editor to type it again."""
        self.edit_word = word
        if self.state == "listening":
            self.edit_after = True
            self.stop()
        elif self.state == "finishing":
            self.edit_after = True
        elif self.state == "idle" and self.popup.text_value and self.popup.result_shown:
            text = self.popup.text_value
            self.popup.hide()
            self.editor.show(text, lambda t: self._insert_edited("", t, 0, [], original=text), lambda: None,
                             word=word, insert_label="Type it ⏎")

    def stop(self):
        if self.state != "listening":
            return
        self.state = "finishing"
        self.recorder.stop()
        if self.cfg["sounds"]:
            sounds.play("stop")
        self.popup.show_finishing()
        self.bubble.set_state("busy")
        threading.Thread(target=self._finish, args=(self.session, self.recorder), daemon=True).start()

    def _finish(self, session, recorder):
        duration = session.duration
        raw = text = ""
        status, err = "failed", None
        try:
            if not recorder.meter.heard_speech and duration < 2:
                session.cancel()
                status = "no_text"
            else:
                raw = session.finish()
                res = format_text(raw, self.cfg, self.dictionary, self.snippets)
                text = res.text
                if text and self.cfg["trailing_space"] and not res.press_enter and not text.endswith("\n"):
                    text += " "
                if not text.strip() and not res.press_enter:
                    status = "no_text"
                    if duration >= 3 and not recorder.meter.heard_speech:
                        err = (f"No sound from the microphone ({self.cfg['mic'] or 'system default'}). "
                               "Pick the right one in Settings → Microphone.")
                elif self.edit_after:
                    GLib.idle_add(self._open_editor, raw, text, duration, res.used_ids)
                    return
                else:
                    time.sleep(0.05)
                    status = self.inserter.insert(text, self.cfg["insert_mode"], res.press_enter)
                    self.store.mark_used(res.used_ids)
                    if status == "inserted":
                        self.typed = (text, raw, time.time(), res.press_enter)
        except Exception as e:
            err = str(e)
            traceback.print_exc()
            if text:
                try:
                    self._clip_set(text)
                    status, err = "copied", f"Typing failed ({e}); copied instead"
                except Exception:
                    pass
        self.store.add_history(raw, text.strip(), duration, status)
        self.last = {"raw": raw, "text": text, "status": status, "error": err, "duration": round(duration, 2),
                     "engine": ("online" if session.cloud_used and not session.cloud_failed else
                                "mixed" if session.cloud_used else
                                "offline (online failed)" if session.cloud_failed else "offline")}
        log("result", json.dumps(self.last, ensure_ascii=False))
        GLib.idle_add(self._done, status, text, err, self.last["engine"])

    def _open_editor(self, raw, text, duration, used_ids):
        self.state = "editing"
        self.popup.hide()
        self.bubble.set_state("busy")
        self.editor.show(text, lambda t: self._insert_edited(raw, t, duration, used_ids, original=text),
                         lambda: self._edit_cancelled(raw, duration), word=self.edit_word)
        return False

    def _edit_cancelled(self, raw, duration):
        self.store.add_history(raw, "", duration, "cancelled")
        self.last = {"raw": raw, "text": "", "status": "cancelled"}
        self.state = "idle"
        self.bubble.set_state("idle")
        self.session = self.recorder = None

    def learn(self, original, edited):
        """Remember the word fixes in an edit. The right word becomes vocabulary at once (it goes
        into the recogniser's prompt); a mistake fixed the same way twice becomes an automatic
        correction. Returns the (wrong, right) pairs seen."""
        from .vocab import learn_from_edit
        pairs = learn_from_edit(original, edited)
        for wrong, right in pairs:
            if not self.store.has_entry(right):
                self.store.add_entry(right)
            if self.store.note_correction(wrong, right) >= 2:
                self.store.add_entry(wrong, right)
        if pairs:
            self.reload_entries()
            log("learned", json.dumps(pairs, ensure_ascii=False))
        return pairs

    def _insert_edited(self, raw, text, duration, used_ids, original=""):
        def work():
            status, err = "failed", None
            try:
                if original:
                    self.learn(original, text)
                status = self.inserter.insert(text, self.cfg["insert_mode"], False)
                self.store.mark_used(used_ids)
                if status == "inserted":
                    self.typed = (text, raw, time.time(), False)
            except Exception as e:
                err = str(e)
                traceback.print_exc()
            self.store.add_history(raw, text.strip(), duration, status)
            self.last = {"raw": raw, "text": text, "status": status, "error": err, "edited": True}
            log("result", json.dumps(self.last, ensure_ascii=False))
            GLib.idle_add(self._done, status, text, err)
        self.state = "finishing"
        threading.Thread(target=work, daemon=True).start()

    def _done(self, status, text, err, engine="offline"):
        self.state = "idle"
        self.bubble.set_state("idle")
        self.session = self.recorder = None
        if status == "inserted":
            self.popup.show_result("Done ✓" if engine != "offline (online failed)" else "Done ✓ (offline)",
                                   text.strip(), "ok", 4, undo=True)
        elif status == "copied":
            self.popup.show_result("Copied. Press Ctrl+V", err or text.strip(), "warn", 5)
        elif status == "no_text":
            self.popup.show_result("Didn't catch that" if not err else "No sound from the microphone",
                                   err or "Nothing was typed.", "warn", 1.6 if not err else 6)
        else:
            self.popup.show_result("Something went wrong", err or "", "err", 4)
        if self.hub and self.hub.win.get_visible():
            self.hub.refresh()
        return False

    def _abort(self, msg):
        self.cancel()
        self.popup.show_result("Microphone problem", msg, "err", 4)

    def cancel(self):
        if self.state != "listening":
            return
        self.state = "idle"
        self.recorder.stop()
        self.session.cancel()
        self.store.add_history(self.partial, "", self.session.duration, "cancelled")
        self.last = {"raw": self.partial, "text": "", "status": "cancelled"}
        self.session = self.recorder = None
        self.bubble.set_state("idle")
        self.popup.show_result("Cancelled", None, "warn", 0.7)

    # read aloud
    def get_reader(self):
        if self.reader is None:
            from .player import Reader
            self.reader = Reader(self.cfg, self.set_option, self._clip_get)
        return self.reader

    def read_command(self, arg):
        """`read` (the shortcut): read the copied text, or pause/resume if it is already loaded.
        `read clip` always starts over; `read file:PATH` reads a file (the CLI's text);
        player controls: play pause toggle back forward faster slower speed N sentence N close."""
        arg = arg.strip()
        verb, _, rest = arg.partition(" ")
        if verb == "file:" or arg.startswith("file:"):
            path = arg[5:]
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError as e:
                return {"ok": False, "error": str(e)}
            if os.path.basename(path).startswith("bolo-read-"):
                try:
                    os.unlink(path)
                except OSError:
                    pass
            return self.get_reader().read(text, "text")
        if not arg:
            return self.get_reader().toggle_or_read_clipboard()
        if arg == "clip":
            return self.get_reader().read_clipboard()
        if self.reader is None and verb in ("close", "stop", "status"):
            return {"ok": True, "visible": False, "state": "idle"}
        r = self.get_reader()
        p = r.player
        actions = {"play": p.play, "pause": p.pause, "toggle": p.toggle,
                   "back": lambda: p.skip(-float(rest or 5)), "forward": lambda: p.skip(float(rest or 5)),
                   "faster": lambda: r.step_speed(1), "slower": lambda: r.step_speed(-1),
                   "speed": lambda: r.set_speed(float(rest)), "seek": lambda: p.seek(float(rest)),
                   "sentence": lambda: r.goto_sentence(int(rest)),
                   "next": lambda: r.jump_sentence(1), "prev": lambda: r.jump_sentence(-1),
                   "close": r.close, "stop": r.close, "show": r.show, "status": lambda: None}
        if verb not in actions:
            return {"ok": False, "error": f"unknown read command {verb}"}
        try:
            actions[verb]()
        except ValueError:
            return {"ok": False, "error": f"bad number: {rest}"}
        return dict(r.status(), ok=True)

    def bubble_menu(self, event=None):
        """Right-click on the floating button: read aloud, or open Bolo."""
        from . import hotkey
        menu = Gtk.Menu()
        items = [(f"🔊  Read copied text aloud   ({hotkey.pretty(self.cfg['read_hotkey'])})",
                  lambda *_: self.get_reader().read_clipboard())]
        if self.reader and self.reader.player.narr is not None:
            items.append(("▶  Show the player", lambda *_: self.reader.show()))
        items.append(("⚙  Open Janeman AI (history, dictionary, settings)", lambda *_: self.show_hub()))
        for label, cb in items:
            it = Gtk.MenuItem(label=label)
            it.connect("activate", cb)
            menu.append(it)
        menu.show_all()
        menu.attach_to_widget(self.bubble.win, None)
        self._menu = menu            # keep a reference while it is open
        if event is not None:
            menu.popup_at_widget(self.bubble.image, Gdk.Gravity.WEST, Gdk.Gravity.EAST, event)
        else:                         # `bolo menu` from a terminal: no click to anchor to
            menu.popup(None, None, None, None, 0, Gtk.get_current_event_time())
        return False

    def _menu_status(self):
        m = getattr(self, "_menu", None)
        if not m or not m.get_visible():
            return None
        out = []
        for it in m.get_children():
            gw = Gtk.Widget.get_window(it)
            a = it.get_allocation()
            _, x, y = gw.get_origin() if gw else (0, 0, 0)
            out.append({"label": it.get_label(), "center": [x + a.x + a.width // 2, y + a.y + a.height // 2]})
        return out

    def show_hub(self, page=None):
        if not self.hub:
            self.hub = self.Hub(self)
        self.hub.show(page)

    # IPC
    def _serve(self):
        path = socket_path()
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        os.chmod(path, 0o600)
        srv.listen(8)
        self.srv = srv
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            conn, _ = self.srv.accept()
            try:
                cmd = conn.recv(4096).decode().strip()
                done = threading.Event()
                box = {}

                def run():
                    try:
                        box["r"] = self.command(cmd)
                    except Exception as e:
                        box["r"] = {"ok": False, "error": str(e)}
                    done.set()
                    return False
                GLib.idle_add(run)
                done.wait(10)
                conn.sendall((json.dumps(box.get("r", {"ok": False, "error": "timeout"}), ensure_ascii=False) + "\n").encode())
            except OSError:
                pass
            finally:
                conn.close()

    def command(self, cmd):
        name, _, arg = cmd.partition(" ")
        actions = {"toggle": self.toggle, "start": self.start, "stop": self.stop, "cancel": self.cancel}
        if name in actions:
            actions[name]()
        elif name == "stealth":
            return self.stealth(arg.strip() != "off")
        elif name == "read":
            return self.read_command(arg)
        elif name == "menu":
            self.bubble_menu()
            return {"ok": True, "items": [c.get_label() for c in self._menu.get_children()],
                    "visible": self._menu.get_visible()}
        elif name == "menu-pick":
            items = self._menu.get_children() if getattr(self, "_menu", None) else []
            if not arg.strip().isdigit() or int(arg) >= len(items):
                return {"ok": False, "error": "no such menu item"}
            self._menu.popdown()
            items[int(arg)].activate()
        elif name == "undo":
            return self.undo(arg.strip() == "raw")
        elif name == "learn":
            wrong, _, right = arg.partition("=")
            if not right.strip():
                self.store.add_entry(wrong)
            else:
                self.store.add_entry(wrong, right)
            self.reload_entries()
        elif name == "edit":
            self.edit(int(arg) if arg.strip().isdigit() else None)
        elif name == "hub" and arg == "close":
            if self.hub:
                self.hub.win.hide()
        elif name == "hub":
            self.show_hub(arg or None)
        elif name == "snap":
            # debug: save what the pop-up looks like right now
            from gi.repository import Gdk
            win = self.popup.win
            if arg.startswith("hub:") and self.hub:
                win = self.hub.win
            elif arg.startswith("bubble:"):
                win = self.bubble.win
            elif arg.startswith("editor:"):
                win = self.editor.win
            elif arg.startswith("reader:") and self.reader:
                win = self.reader.win
            arg = arg.split(":", 1)[1] if arg.split(":", 1)[0] in ("hub", "bubble", "editor", "reader") else arg
            gw = win.get_window()
            pb = Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height())
            pb.savev(arg, "png", [], [])
        elif name == "bubble":
            self.set_option("bubble", arg != "off")
        elif name == "quit":
            GLib.timeout_add(100, Gtk.main_quit)
        elif name not in ("status", "ping"):
            return {"ok": False, "error": f"unknown command {name}"}
        return {"ok": True, "state": self.state, "partial": self.partial, "last": self.last,
                "backend": self.inserter.backend,
                "popup_visible": self.popup.win.get_visible(), "popup_text": self.popup.text_value,
                "popup_status": self.popup.status.get_text(),
                "hub_visible": bool(self.hub and self.hub.win.get_visible()),
                "done_button": self._button_center(self.popup.done_btn),
                "copy_button": self._button_center(self.popup.copy_btn),
                "edit_button": self._button_center(self.popup.edit_btn),
                "editor_visible": self.editor.visible, "editor_text": self.editor.text(),
                "editor_cursor": self.editor.buf.get_iter_at_mark(self.editor.buf.get_insert()).get_offset(),
                "editor_focused": self.editor.win.has_toplevel_focus(),
                "word_centers": self.popup.word_centers(),
                "editor_insert_button": self._button_center(self.editor.insert_btn),
                "bubble": self.bubble.center() if self.bubble.visible else None,
                "bubble_state": self.bubble.state,
                "reader": self.reader.status() if self.reader else None,
                "menu": self._menu_status(),
                "popup_size": list(self.popup.win.get_size()),
                "online": {"enabled": bool(self.cfg["online"]), "has_key": bool(cloud.load_key()),
                           "available": bool(self.cloud and self.cloud.available),
                           "error": self.cloud.last_error if self.cloud else None}}

    def _button_center(self, btn):
        gw = btn.get_window()
        if not gw or not btn.get_visible():
            return None
        _, x, y = gw.get_origin()
        a = btn.get_allocation()
        return [x + a.x + a.width // 2, y + a.y + a.height // 2]


def acquire_lock():
    """Only one Bolo per socket. A second copy would show a second button and pop-up."""
    import fcntl
    f = open(socket_path() + ".lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return f


def main():
    lock = acquire_lock()
    if lock is None:
        log("another Bolo is already running; exiting")
        return
    app = App()
    log("ready on", socket_path())
    try:
        Gtk.main()
    finally:
        try:
            os.unlink(socket_path())
        except OSError:
            pass
    del app
