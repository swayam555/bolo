"""The Hub: history, dictionary, snippets, style and settings."""
import datetime

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from . import cloud, hotkey  # noqa: E402

CSS = b"""
.hub-title { font-size: 20px; font-weight: 700; }
.hub-sub { opacity: 0.65; }
.stat-num { font-size: 26px; font-weight: 700; }
.stat-lbl { opacity: 0.65; font-size: 12px; }
.stat { padding: 10px 16px; border-radius: 12px; background-color: alpha(currentColor, 0.06); }
.hist-text { font-size: 14px; }
.hist-meta { opacity: 0.55; font-size: 11px; }
"""


def _title(text, sub=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    t = Gtk.Label(label=text, xalign=0)
    t.get_style_context().add_class("hub-title")
    box.pack_start(t, False, False, 0)
    if sub:
        s = Gtk.Label(label=sub, xalign=0)
        s.set_line_wrap(True)
        s.get_style_context().add_class("hub-sub")
        box.pack_start(s, False, False, 0)
    return box


def _page():
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.set_border_width(22)
    return box


def _swallow_scroll(widget, _event):
    """Stops the widget's own scroll handling (which changes its value) but returns False so the
    event still reaches the page, which scrolls normally."""
    widget.stop_emission_by_name("scroll-event")
    return False


def _lock_scroll(widget):
    """Scrolling the page with the mouse wheel must never change a dropdown or number box under the
    pointer (GTK does that by default: it silently switched the microphone to a dead one)."""
    if isinstance(widget, (Gtk.ComboBox, Gtk.SpinButton)):
        widget.connect("scroll-event", _swallow_scroll)
    if isinstance(widget, Gtk.Container):
        widget.foreach(_lock_scroll)


class Hub:
    def __init__(self, app):
        self.app = app
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.win = w = Gtk.Window(title="Janeman AI")
        w.set_wmclass("bolo-hub", "Bolo-hub")
        w.set_icon_name("audio-input-microphone")
        w.set_default_size(820, 580)
        w.connect("delete-event", lambda *a: w.hide() or True)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        side = Gtk.StackSidebar(stack=self.stack)
        side.set_size_request(170, -1)
        paned = Gtk.Box()
        paned.pack_start(side, False, False, 0)
        paned.pack_start(self.stack, True, True, 0)
        w.add(paned)

        self.stack.add_titled(self._home(), "home", "Home")
        self.stack.add_titled(self._entries(False), "dictionary", "Dictionary")
        self.stack.add_titled(self._entries(True), "snippets", "Snippets")
        self.stack.add_titled(self._read_aloud(), "read", "Read aloud")
        self.stack.add_titled(self._style(), "style", "Style")
        self.stack.add_titled(self._settings(), "settings", "Settings")

    def show(self, page=None):
        self.refresh()
        self.win.show_all()
        if page:
            self.stack.set_visible_child_name(page)
        self.win.present()

    def refresh(self):
        self._fill_history()
        for snip in (False, True):
            self._fill_entries(snip)

    # Home
    def _home(self):
        p = _page()
        p.pack_start(_title("Janeman AI", f"Press {hotkey.pretty(self.app.cfg['hotkey'])} or click the Janeman AI icon, "
                                    "speak, then press it again (or ✓). Hindi comes out in English letters."),
                     False, False, 0)
        stats = Gtk.Box(spacing=10)
        self.stat_labels = {}
        for key, lbl in (("words", "words dictated"), ("n", "dictations"), ("wpm", "words / minute")):
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            b.get_style_context().add_class("stat")
            num = Gtk.Label(label="0", xalign=0)
            num.get_style_context().add_class("stat-num")
            sub = Gtk.Label(label=lbl, xalign=0)
            sub.get_style_context().add_class("stat-lbl")
            b.pack_start(num, False, False, 0)
            b.pack_start(sub, False, False, 0)
            self.stat_labels[key] = num
            stats.pack_start(b, False, False, 0)
        p.pack_start(stats, False, False, 0)

        bar = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry(placeholder_text="Search history")
        self.search.connect("search-changed", lambda *_: self._fill_history())
        bar.pack_start(self.search, True, True, 0)
        clear = Gtk.Button(label="Clear history")
        clear.connect("clicked", self._clear_history)
        bar.pack_start(clear, False, False, 0)
        p.pack_start(bar, False, False, 0)

        self.hist = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.add(self.hist)
        p.pack_start(sc, True, True, 0)
        return p

    def _fill_history(self):
        if not hasattr(self, "hist"):
            return
        for c in self.hist.get_children():
            self.hist.remove(c)
        st = self.app.store.stats()
        for k, lab in self.stat_labels.items():
            lab.set_text(f"{st[k]:,}")
        rows = self.app.store.history(200, self.search.get_text().strip())
        if not rows:
            self.hist.add(Gtk.Label(label="Nothing yet. Your dictations show up here.", margin=24))
        for r in rows:
            row = Gtk.Box(spacing=8, margin=8)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            txt = Gtk.Label(label=r["final_text"] or f"({r['status'].replace('_', ' ')})", xalign=0)
            txt.set_line_wrap(True)
            txt.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            txt.set_selectable(True)
            txt.get_style_context().add_class("hist-text")
            when = datetime.datetime.fromtimestamp(r["ts"]).strftime("%d %b, %H:%M")
            meta = Gtk.Label(label=f"{when} · {r['duration']:.0f}s · {r['status']}", xalign=0)
            meta.get_style_context().add_class("hist-meta")
            col.pack_start(txt, False, False, 0)
            col.pack_start(meta, False, False, 0)
            row.pack_start(col, True, True, 0)
            if r["final_text"]:
                cp = Gtk.Button.new_from_icon_name("edit-copy-symbolic", Gtk.IconSize.BUTTON)
                cp.set_tooltip_text("Copy")
                cp.connect("clicked", lambda _b, t=r["final_text"]: self._copy(t))
                row.pack_start(cp, False, False, 0)
            rm = Gtk.Button.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON)
            rm.set_tooltip_text("Delete")
            rm.connect("clicked", lambda _b, i=r["id"]: (self.app.store.delete_history(i), self._fill_history()))
            row.pack_start(rm, False, False, 0)
            self.hist.add(row)
        self.hist.show_all()

    def _copy(self, text):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)

    def _clear_history(self, *_):
        d = Gtk.MessageDialog(transient_for=self.win, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.OK_CANCEL, text="Delete all history?")
        if d.run() == Gtk.ResponseType.OK:
            self.app.store.delete_history()
            self._fill_history()
        d.destroy()

    # Dictionary / Snippets
    def _entries(self, snippets):
        p = _page()
        if snippets:
            p.pack_start(_title("Snippets", "Say the trigger, get the full text. "
                                            "Example: say “my email” → your email address."), False, False, 0)
            a_ph, b_ph = "Trigger, e.g. my email", "Text to insert"
        else:
            p.pack_start(_title("Dictionary", "Names and jargon Janeman AI should recognise. "
                                              "Add a replacement to fix a word it keeps getting wrong "
                                              "(e.g. “cooper netes” → “Kubernetes”)."), False, False, 0)
            a_ph, b_ph = "Word or phrase", "Replace with (optional)"
        form = Gtk.Box(spacing=8)
        a = Gtk.Entry(placeholder_text=a_ph)
        b = Gtk.Entry(placeholder_text=b_ph)
        add = Gtk.Button(label="Add")
        add.get_style_context().add_class("suggested-action")
        err = Gtk.Label(xalign=0)

        def do_add(*_):
            try:
                self.app.store.add_entry(a.get_text(), b.get_text(), snippets)
                a.set_text("")
                b.set_text("")
                err.set_text("")
                self._fill_entries(snippets)
                self.app.reload_entries()
            except ValueError as e:
                err.set_text(str(e))
        add.connect("clicked", do_add)
        b.connect("activate", do_add)
        a.connect("activate", do_add)
        form.pack_start(a, True, True, 0)
        form.pack_start(b, True, True, 0)
        form.pack_start(add, False, False, 0)
        p.pack_start(form, False, False, 0)
        p.pack_start(err, False, False, 0)
        lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.add(lb)
        p.pack_start(sc, True, True, 0)
        setattr(self, "snip_list" if snippets else "dict_list", lb)
        return p

    def _fill_entries(self, snippets):
        lb = getattr(self, "snip_list" if snippets else "dict_list", None)
        if lb is None:
            return
        for c in lb.get_children():
            lb.remove(c)
        rows = self.app.store.entries(snippets)
        if not rows:
            lb.add(Gtk.Label(label="Empty.", margin=20))
        for e in rows:
            row = Gtk.Box(spacing=8, margin=8)
            label = e["phrase"] + (f"  →  {e['replacement']}" if e["replacement"] else "")
            lab = Gtk.Label(label=label, xalign=0)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            row.pack_start(lab, True, True, 0)
            uses = Gtk.Label(label=f"used {e['uses']}×" if e["uses"] else "")
            uses.get_style_context().add_class("hist-meta")
            row.pack_start(uses, False, False, 0)
            rm = Gtk.Button.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON)
            rm.connect("clicked", lambda _b, i=e["id"], s=snippets: (self.app.store.delete_entry(i),
                                                                      self._fill_entries(s),
                                                                      self.app.reload_entries()))
            row.pack_start(rm, False, False, 0)
            lb.add(row)
        lb.show_all()

    # Style
    def _style(self):
        p = _page()
        p.pack_start(_title("Style", "How your words are written."), False, False, 0)
        cfg = self.app.cfg
        group = None
        examples = {
            "formal": ("Formal", "Tum kya kar rahe ho? Main kal office aaunga."),
            "casual": ("Casual (default)", "Tum kya kar rahe ho? Main kal office aaunga"),
            "very_casual": ("Very casual", "tum kya kar rahe ho? main kal office aaunga"),
        }
        for key, (name, ex) in examples.items():
            rb = Gtk.RadioButton.new_with_label_from_widget(group, name)
            group = group or rb
            rb.set_active(cfg["style"] == key)
            rb.connect("toggled", lambda b, k=key: b.get_active() and self.app.set_option("style", k))
            p.pack_start(rb, False, False, 0)
            exl = Gtk.Label(label=ex, xalign=0, margin_start=28)
            exl.get_style_context().add_class("hist-meta")
            p.pack_start(exl, False, False, 0)
        p.pack_start(Gtk.Separator(), False, False, 6)
        p.pack_start(self._switch("Chat spelling for Hindi words",
                                  "mainne → maine, kyonki → kyunki, chaahie → chahiye", "casual_spelling"), False, False, 0)
        p.pack_start(self._switch("Remove filler words", "um, uh, hmm", "remove_fillers"), False, False, 0)
        p.pack_start(self._switch("Small numbers as words",
                                  "“bank ke liye 2” → “bank ke liye do”, “I said 1” → “I said one”. "
                                  "Times, money and big numbers stay digits", "numbers_as_words"), False, False, 0)
        p.pack_start(self._switch("Voice commands",
                                  "“new line”, “new paragraph”, “press enter” at the end, and the delete commands below",
                                  "voice_commands"), False, False, 0)
        help_text = ("Fix mistakes while speaking:\n"
                     "  “scratch that” · “delete last sentence” · “ye hata do” · “isko hatao”  →  removes the last sentence\n"
                     "  “delete last word” · “delete last 3 words” · “aakhiri shabd hatao”  →  removes words\n"
                     "  “delete the word Monday” · “delete the words in the evening”  →  removes exactly that\n"
                     "  “delete everything” · “start over” · “sab hata do”  →  clears it all")
        hl = Gtk.Label(label=help_text, xalign=0, margin_start=4)
        hl.get_style_context().add_class("hist-meta")
        p.pack_start(hl, False, False, 0)
        p.pack_start(self._switch("Add a space after each dictation", None, "trailing_space"), False, False, 0)
        return p

    def _switch(self, title, sub, key):
        row = Gtk.Box(spacing=12)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        col.pack_start(Gtk.Label(label=title, xalign=0), False, False, 0)
        if sub:
            s = Gtk.Label(label=sub, xalign=0)
            s.get_style_context().add_class("hist-meta")
            col.pack_start(s, False, False, 0)
        row.pack_start(col, True, True, 0)
        sw = Gtk.Switch(active=bool(self.app.cfg[key]), valign=Gtk.Align.CENTER)
        sw.connect("notify::active", lambda s, _p: self.app.set_option(key, s.get_active()))
        row.pack_start(sw, False, False, 0)
        return row

    # Read aloud
    def _read_aloud(self):
        from .speech import SPEEDS, VOICES, KokoroVoice
        p = _page()
        cfg = self.app.cfg
        p.pack_start(_title("Read aloud", f"Copy any text (a Claude or ChatGPT answer, an article) and press "
                                          f"{hotkey.pretty(cfg['read_hotkey'])}: Janeman AI reads it to you in an Indian "
                                          "accent. Press it again to pause. Or paste text below."), False, False, 0)
        self.read_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8,
                                      top_margin=6, bottom_margin=6)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_min_content_height(170)
        sc.set_shadow_type(Gtk.ShadowType.IN)
        sc.add(self.read_view)
        p.pack_start(sc, True, True, 0)
        row = Gtk.Box(spacing=8)
        self.read_btn = Gtk.Button(label="🔊  Read this")
        self.read_btn.get_style_context().add_class("suggested-action")

        def read_pasted(*_):
            b = self.read_view.get_buffer()
            text = b.get_text(b.get_start_iter(), b.get_end_iter(), False)
            r = self.app.get_reader().read(text)
            self.read_msg.set_text("" if r.get("ok") else "Paste some text first.")
        self.read_btn.connect("clicked", read_pasted)
        clip = Gtk.Button(label="📋  Read what I copied")
        clip.connect("clicked", lambda *_: self.app.get_reader().read_clipboard())
        clear = Gtk.Button(label="Clear")
        clear.connect("clicked", lambda *_: self.read_view.get_buffer().set_text(""))
        row.pack_start(self.read_btn, False, False, 0)
        row.pack_start(clip, False, False, 0)
        row.pack_start(clear, False, False, 0)
        self.read_msg = Gtk.Label(xalign=0)
        self.read_msg.get_style_context().add_class("hist-meta")
        row.pack_start(self.read_msg, False, False, 0)
        p.pack_start(row, False, False, 0)

        grid = Gtk.Grid(column_spacing=14, row_spacing=12)
        voice = Gtk.ComboBoxText()
        offline_ok = KokoroVoice.available()
        for k, (eng, _n, label, *_o) in VOICES.items():
            voice.append(k, label + ("" if eng != "kokoro" or offline_ok else " — run: bolo setup --voice"))
        voice.set_active_id(cfg["read_voice"] if cfg["read_voice"] in VOICES else "janeman")
        note = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        note.get_style_context().add_class("hist-meta")

        def voice_note(c):
            online = VOICES.get(c.get_active_id(), VOICES["janeman"])[0] == "edge"
            note.set_text("Online voices are free and need no key, but the text is sent to Microsoft's read-aloud "
                          "service. Pick an offline voice for confidential text." + (
                              " If the internet is down, Janeman AI switches to the offline voice." if offline_ok else "")
                          if online else "Offline: the text never leaves this computer. Starts in about a second; "
                          "above ~1.5× it may pause briefly to catch up.")
        voice.connect("changed", lambda c: (self.app.set_option("read_voice", c.get_active_id()), voice_note(c)))
        voice_note(voice)
        grid.attach(Gtk.Label(label="Voice", xalign=0), 0, 0, 1, 1)
        grid.attach(voice, 1, 0, 1, 1)
        grid.attach(note, 1, 1, 1, 1)
        speed = Gtk.ComboBoxText()
        for v in SPEEDS:
            speed.append(str(v), f"{v:g}×")
        cur = min(SPEEDS, key=lambda v: abs(v - float(cfg["read_speed"])))
        speed.set_active_id(str(cur))

        def set_speed(c):
            v = float(c.get_active_id())
            self.app.set_option("read_speed", v)
            if self.app.reader:
                self.app.reader.player.set_speed(v)
        speed.connect("changed", set_speed)
        grid.attach(Gtk.Label(label="Speed", xalign=0), 0, 2, 1, 1)
        grid.attach(speed, 1, 2, 1, 1)
        hk = Gtk.Box(spacing=6)
        entry = Gtk.Entry(text=cfg["read_hotkey"], width_chars=24)
        apply = Gtk.Button(label="Apply")
        msg = Gtk.Label(xalign=0)
        msg.get_style_context().add_class("hist-meta")

        def apply_hk(*_):
            ok, m = hotkey.install_read(entry.get_text().strip())
            msg.set_text(m)
            if ok:
                self.app.set_option("read_hotkey", entry.get_text().strip())
        apply.connect("clicked", apply_hk)
        hk.pack_start(entry, False, False, 0)
        hk.pack_start(apply, False, False, 0)
        grid.attach(Gtk.Label(label="Shortcut", xalign=0), 0, 3, 1, 1)
        grid.attach(hk, 1, 3, 1, 1)
        grid.attach(msg, 1, 4, 1, 1)
        p.pack_start(grid, False, False, 0)
        tips = Gtk.Label(xalign=0, label=(
            "In the player: ⟲ 5 / 5 ⟳ jump 5 seconds, ⏮ ⏭ go by sentence, − / + change speed (0.5× to 2.5×, "
            "the voice keeps its pitch),\nclick any sentence to start there, drag the ⠿ row to move the player. "
            "Code blocks are skipped; links are read as their site name."))
        tips.get_style_context().add_class("hist-meta")
        p.pack_start(tips, False, False, 0)
        _lock_scroll(p)
        return p

    # Settings
    def _settings(self):
        p = _page()
        p.pack_start(_title("Settings"), False, False, 0)
        cfg = self.app.cfg
        grid = Gtk.Grid(column_spacing=14, row_spacing=12)
        r = 0

        def add(label, widget):
            nonlocal r
            grid.attach(Gtk.Label(label=label, xalign=0), 0, r, 1, 1)
            grid.attach(widget, 1, r, 1, 1)
            r += 1

        # online engine
        sw = Gtk.Switch(active=bool(cfg["online"]), halign=Gtk.Align.START)
        sw.connect("notify::active", lambda s, _p: self.app.set_option("online", s.get_active()))
        add("Online accuracy (free)", sw)
        eng = Gtk.ComboBoxText()
        eng.append("groq", "Groq: Whisper large-v3 (default)")
        eng.append("gemini", "Google Gemini: free tier, fastest")
        eng.set_active_id(cfg["online_engine"] if cfg["online_engine"] in ("groq", "gemini") else "groq")
        self.eng_note = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.eng_note.get_style_context().add_class("hist-meta")

        def eng_note(c):
            self.eng_note.set_text(
                "Privacy: Google says it may use audio and text sent on its free tier to improve its products. "
                "Do not dictate confidential things with this engine. Switch back to Groq (or turn online off) for those."
                if c.get_active_id() == "gemini" else
                "Groq: your audio goes to Groq to be transcribed. Turn online off to keep everything on this computer.")
        eng.connect("changed", lambda c: (self.app.set_option("online_engine", c.get_active_id()), eng_note(c)))
        add("Online engine", eng)
        grid.attach(self.eng_note, 1, r, 1, 1)
        r += 1
        gb = Gtk.Box(spacing=6)
        self.gkey_entry = Gtk.Entry(width_chars=34, visibility=False, placeholder_text="paste your free Google AI Studio key")
        if cloud.load_gemini_key():
            self.gkey_entry.set_text(cloud.load_gemini_key())
        gbtn = Gtk.Button(label="Save")

        def save_gkey(*_):
            cloud.save_gemini_key(self.gkey_entry.get_text())
            self.key_msg.set_text("Google key saved." if cloud.load_gemini_key() else "Google key removed.")
        gbtn.connect("clicked", save_gkey)
        gb.pack_start(self.gkey_entry, False, False, 0)
        gb.pack_start(gbtn, False, False, 0)
        add("Google key", gb)
        glink = Gtk.LinkButton.new_with_label("https://aistudio.google.com/apikey", "Get a free Google key")
        glink.set_halign(Gtk.Align.START)
        grid.attach(glink, 1, r, 1, 1)
        r += 1
        eng_note(eng)          # only the note: opening Settings must never write the config file
        kb = Gtk.Box(spacing=6)
        self.key_entry = Gtk.Entry(width_chars=34, visibility=False,
                                   placeholder_text="paste your free Groq key (gsk_…)")
        if cloud.load_key():
            self.key_entry.set_text(cloud.load_key())
        key_btn = Gtk.Button(label="Save")
        self.key_msg = Gtk.Label(xalign=0)
        self.key_msg.get_style_context().add_class("hist-meta")

        def save_key(*_):
            cloud.save_key(self.key_entry.get_text())
            self.key_msg.set_text("Saved. Next dictation uses the online engine." if cloud.load_key()
                                  else "Key removed. Janeman AI works offline.")
        key_btn.connect("clicked", save_key)
        kb.pack_start(self.key_entry, False, False, 0)
        kb.pack_start(key_btn, False, False, 0)
        add("Groq key", kb)
        link = Gtk.LinkButton.new_with_label("https://console.groq.com/keys", "Get a free key (no card needed)")
        link.set_halign(Gtk.Align.START)
        grid.attach(link, 1, r, 1, 1)
        r += 1
        grid.attach(self.key_msg, 1, r, 1, 1)
        r += 1

        hk = Gtk.Box(spacing=6)
        self.hk_entry = Gtk.Entry(text=cfg["hotkey"], width_chars=24)
        hk_btn = Gtk.Button(label="Apply")
        self.hk_msg = Gtk.Label(xalign=0)
        self.hk_msg.get_style_context().add_class("hist-meta")

        def apply_hotkey(*_):
            ok, msg = hotkey.install(self.hk_entry.get_text().strip())
            self.hk_msg.set_text(msg)
            if ok:
                self.app.set_option("hotkey", self.hk_entry.get_text().strip())
        hk_btn.connect("clicked", apply_hotkey)
        hk.pack_start(self.hk_entry, False, False, 0)
        hk.pack_start(hk_btn, False, False, 0)
        add("Shortcut (toggle)", hk)
        grid.attach(self.hk_msg, 1, r, 1, 1)
        r += 1

        mode = Gtk.ComboBoxText()
        for k, v in (("type", "Type it (works everywhere)"), ("paste", "Paste it (Ctrl+V)"),
                     ("clipboard", "Only copy to clipboard")):
            mode.append(k, v)
        mode.set_active_id(cfg["insert_mode"])
        mode.connect("changed", lambda c: self.app.set_option("insert_mode", c.get_active_id()))
        add("How to insert", mode)

        eng = Gtk.ComboBoxText()
        for k, v in (("small.en", "Best (a few seconds slower per English sentence)"),
                     ("base.en", "Faster"), ("", "Off (Hinglish model only)")):
            eng.append(k, v)
        eng.set_active_id(cfg["english_model"])
        eng.connect("changed", lambda c: self.app.set_option("english_model", c.get_active_id() or ""))
        add("Indian-accent English", eng)

        hin = Gtk.ComboBoxText()
        hin.append("small-hindi", "Best (re-checks pure Hindi sentences, a few seconds slower)")
        hin.append("", "Off (Hinglish model only)")
        hin.set_active_id(cfg["hindi_model"])
        hin.connect("changed", lambda c: self.app.set_option("hindi_model", c.get_active_id() or ""))
        add("Hindi accuracy", hin)

        mic = Gtk.ComboBoxText()
        mic.append("", "System default")
        for name, desc in self.app.list_mics():
            mic.append(name, desc)
        mic.set_active_id(cfg["mic"] if cfg["mic"] else "")
        mic.connect("changed", lambda c: self.app.set_option("mic", c.get_active_id() or ""))
        add("Microphone", mic)

        auto = Gtk.SpinButton.new_with_range(0, 30, 1)
        auto.set_value(cfg["auto_stop_silence"])
        auto.connect("value-changed", lambda s: self.app.set_option("auto_stop_silence", int(s.get_value())))
        add("Auto-stop after silence (s, 0 = off)", auto)

        for key, label in (("bubble", "Floating Janeman AI button"),
                           ("ignore_background", "Ignore background voices (people nearby, TV)"),
                           ("sounds", "Start/stop sounds"),
                           ("live_preview", "Live text while speaking"),
                           ("builtin_terms", "Spell tech and brand words right (GitHub, WhatsApp, UPI…)"),
                           ("edit_before_typing", "Edit before typing (always open the editor)")):
            sw = Gtk.Switch(active=bool(cfg[key]), halign=Gtk.Align.START)
            sw.connect("notify::active", lambda s, _p, k=key: self.app.set_option(k, s.get_active()))
            add(label, sw)

        p.pack_start(grid, False, False, 0)
        info = Gtk.Label(xalign=0, label=(
            f"Speech models: Oriserve Whisper-Hindi2Hinglish-Swift for Hindi/Hinglish, OpenAI Whisper "
            f"{self.app.cfg['english_model'] or '(off)'} for English sentences. Offline, on your CPU\n"
            f"Typing backend: {self.app.inserter.backend}\n"
            "Offline: everything stays on this computer. Online (with a Groq key): your speech is sent to\n"
            "Groq for Whisper large-v3 and an LLM formatting step; offline is used whenever that fails."))
        info.get_style_context().add_class("hist-meta")
        p.pack_start(info, False, False, 8)
        _lock_scroll(p)
        return p
