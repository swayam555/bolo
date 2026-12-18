"""First run: pick Standard or Lite, optionally paste a free Groq key, download the
speech models (verified), set the shortcut and start-at-login."""
import json
import os
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

from . import cloud, desktop, hotkey, models  # noqa: E402
from .config import Config  # noqa: E402

CSS = b"""
#setup { background-color: #17171d; }
#setup label { color: #f4f4f6; }
#setup .dim { color: rgba(255,255,255,0.6); font-size: 12px; }
#setup .big { font-size: 22px; font-weight: 700; }
#setup radiobutton label, #setup checkbutton label { color: #f4f4f6; }
#setup entry { background-color: rgba(255,255,255,0.08); color: #fff; border: 1px solid rgba(255,255,255,0.15); }
#setup progressbar trough { min-height: 8px; background-color: rgba(255,255,255,0.1); border-radius: 4px; }
#setup progressbar progress { min-height: 8px; border-radius: 4px; background-image: linear-gradient(90deg, #ffb547, #e5306b); }
#setup button.go { background-image: linear-gradient(90deg, #ff8a3d, #e5306b); color: #fff; font-weight: 700;
  border: none; border-radius: 10px; padding: 8px 22px; }
#setup .err { color: #ff6369; }
"""


class SetupWindow:
    def __init__(self, on_finished):
        self.on_finished = on_finished
        self.ok = False
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gtk.Window().get_screen(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.win = w = Gtk.Window(title="Welcome to Janeman AI")
        w.set_name("setup")
        w.set_default_size(560, -1)
        w.set_resizable(False)
        w.set_position(Gtk.WindowPosition.CENTER)
        w.set_icon_from_file(str(desktop.ASSETS / "bolo.svg"))
        w.connect("destroy", lambda *_: self.on_finished(self.ok))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=28)
        w.add(box)
        head = Gtk.Box(spacing=16)
        logo = GdkPixbuf.Pixbuf.new_from_file_at_size(str(desktop.ASSETS / "bolo.svg"), 72, 72)
        head.pack_start(Gtk.Image.new_from_pixbuf(logo), False, False, 0)
        hv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        t = Gtk.Label(label="Welcome to Janeman AI", xalign=0)
        t.get_style_context().add_class("big")
        hv.pack_start(t, False, False, 0)
        hv.pack_start(self._dim("Speak Hindi, English or both. Janeman AI types it in English letters, wherever your cursor is."),
                      False, False, 0)
        head.pack_start(hv, True, True, 0)
        box.pack_start(head, False, False, 0)

        self.std = Gtk.RadioButton.new_with_label(None, "Standard: best offline accuracy (about 1 GB download)")
        self.lite = Gtk.RadioButton.new_with_label_from_widget(self.std, "Lite: small download (about 80 MB), best with the free online engine")
        box.pack_start(self.std, False, False, 0)
        box.pack_start(self.lite, False, False, 0)

        box.pack_start(Gtk.Separator(), False, False, 4)
        box.pack_start(Gtk.Label(label="Free online accuracy (optional)", xalign=0), False, False, 0)
        box.pack_start(self._dim("With a free Groq key Janeman AI also uses Whisper large-v3 online: in tests about 10% fewer wrong\n"
                                 "words for Hindi and Hinglish, and less work for your CPU. Your speech is then sent to\n"
                                 "Groq. Without a key everything stays offline."),
                       False, False, 0)
        kb = Gtk.Box(spacing=8)
        self.key = Gtk.Entry(visibility=False, placeholder_text="gsk_… (you can add it later in Settings)")
        self.key.set_text(cloud.load_key() or "")
        kb.pack_start(self.key, True, True, 0)
        kb.pack_start(Gtk.LinkButton.new_with_label("https://console.groq.com/keys", "Get a free key"), False, False, 0)
        box.pack_start(kb, False, False, 0)

        box.pack_start(Gtk.Separator(), False, False, 4)
        self.autostart = Gtk.CheckButton(label="Start Janeman AI when I log in (first dictation starts instantly)")
        self.autostart.set_active(True)
        box.pack_start(self.autostart, False, False, 0)
        self.shortcut = Gtk.CheckButton(label=f"Use the shortcut {hotkey.pretty(Config()['hotkey'])} to start and stop")
        self.shortcut.set_active(True)
        self.shortcut.set_sensitive(hotkey.supported())
        box.pack_start(self.shortcut, False, False, 0)

        self.progress = Gtk.ProgressBar(show_text=False)
        self.progress.set_no_show_all(True)
        box.pack_start(self.progress, False, False, 0)
        self.msg = Gtk.Label(xalign=0, wrap=True)
        self.msg.get_style_context().add_class("dim")
        box.pack_start(self.msg, False, False, 0)
        row = Gtk.Box()
        row.pack_start(Gtk.Box(), True, True, 0)
        self.go = Gtk.Button(label="Download and start")
        self.go.get_style_context().add_class("go")
        self.go.connect("clicked", self._start)
        row.pack_start(self.go, False, False, 0)
        box.pack_start(row, False, False, 0)
        w.show_all()
        # tests: where the controls are and what the window says (BOLO_SETUP_STATE=file)
        self.state_file = os.environ.get("BOLO_SETUP_STATE")
        if self.state_file:
            GLib.timeout_add(200, self._dump)

    def _dump(self):
        def center(wd):
            gw = wd.get_window()
            if not gw or not wd.get_visible():
                return None
            _, x, y = gw.get_origin()
            a = wd.get_allocation()
            return [x + a.x + a.width // 2, y + a.y + a.height // 2]
        state = {"go": center(self.go), "lite": center(self.lite), "shortcut": center(self.shortcut),
                 "autostart": center(self.autostart), "message": self.msg.get_text(),
                 "progress": self.progress.get_fraction(), "go_label": self.go.get_label()}
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, self.state_file)
        gw = self.win.get_window()
        if gw and not os.path.exists(self.state_file + ".png"):
            from gi.repository import Gdk
            Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()).savev(
                self.state_file + ".png", "png", [], [])
        return not self.ok

    def _dim(self, text):
        lb = Gtk.Label(label=text, xalign=0, wrap=True)
        lb.get_style_context().add_class("dim")
        return lb

    def _start(self, *_):
        plan = "lite" if self.lite.get_active() else "standard"
        self.go.set_sensitive(False)
        for wdg in (self.std, self.lite, self.key):
            wdg.set_sensitive(False)
        self.progress.show()
        self.msg.get_style_context().remove_class("err")
        threading.Thread(target=self._download, args=(plan,), daemon=True).start()

    def _download(self, plan):
        todo = models.missing(plan)
        try:
            for i, name in enumerate(todo, 1):
                about = models.CATALOG[name]["about"]
                GLib.idle_add(self.msg.set_text, f"Downloading {i} of {len(todo)}: {about}")
                models.download(name, lambda d, t: GLib.idle_add(self.progress.set_fraction, d / t))
        except Exception as e:
            GLib.idle_add(self._failed, str(e))
            return
        GLib.idle_add(self._finish, plan)

    def _failed(self, err):
        self.msg.set_text(f"Download failed: {err}\nCheck your internet connection and try again.")
        self.msg.get_style_context().add_class("err")
        self.go.set_label("Try again")
        for wdg in (self.go, self.std, self.lite, self.key):
            wdg.set_sensitive(True)
        return False

    def _finish(self, plan):
        cfg = Config()
        if plan == "lite":
            cfg["english_model"] = ""
            cfg["hindi_model"] = ""
        cfg.save()
        if self.key.get_text().strip():
            cloud.save_key(self.key.get_text())
        desktop.install_menu_entries()
        desktop.set_autostart(self.autostart.get_active())
        if self.shortcut.get_active() and hotkey.supported():
            try:
                hotkey.install(cfg["hotkey"])
            except Exception:
                pass
        self.ok = True
        self.win.destroy()
        return False


def run():
    """Shows the setup window; returns True when the models are installed."""
    done = {}
    SetupWindow(lambda ok: (done.setdefault("ok", ok), Gtk.main_quit()))
    Gtk.main()
    return bool(done.get("ok"))
