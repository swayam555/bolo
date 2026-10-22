# Troubleshooting

Start with the log, which usually says what went wrong:

```bash
tail -40 ~/.local/share/bolo/bolo.log
bolo status
```

## Nothing happens when I press Ctrl+Super+Space

- Super is the Windows-logo key. Press all three together.
- Check the shortcut exists: GNOME Settings → Keyboard → View and Customise Shortcuts → Custom Shortcuts → **Bolo**.
  If it's missing, run `bolo hotkey`.
- Another app may already use the combination. Pick another: `bolo hotkey '<Control><Alt>d'`.
- Not on GNOME? Bind the command `bolo toggle` to a key in your desktop's keyboard settings.

## The bars in the pop-up don't move, or "Didn't catch that"

- Check the right microphone is selected: Settings → Microphone, and your system's Sound settings.
- Make sure the mic isn't muted (some laptops have a mic-mute key).
- Test it: `arecord -d 3 test.wav && aplay test.wav`.
- Bolo records with PipeWire (`pw-record`) or, on PulseAudio systems, ALSA (`arecord`). Force one with
  `BOLO_AUDIO_BACKEND=alsa bolo quit; BOLO_AUDIO_BACKEND=alsa bolo toggle`.

## The text appears in the pop-up but isn't typed

- On **GNOME** typing works through GNOME's remote-desktop interface, with no setup. Make sure the cursor was in a text field.
- On **other desktops** install `xdotool` (X11) or `wtype` (Sway, Hyprland). Without them Bolo copies the text and the
  pop-up says *Copied. Press Ctrl+V*.
- KDE Plasma on Wayland hasn't been tested. If typing doesn't work there, use Settings → How to insert → **Paste it** or **Only copy**.
- Characters outside the keyboard (₹, emoji) are pasted with Ctrl+V. Your clipboard is restored afterwards.

## It's slow, or the live text lags

- After you stop, the text normally arrives in 1–5 s. For faster results set Settings → **Hindi accuracy → Off**.
- On older computers also set **Indian-accent English → Faster**, or turn off **Live text while speaking**.
- The free online engine does the heavy work on Groq's servers, so add a key if your CPU is slow.
- Bolo needs about 2 GB of free RAM with the Standard models. Close big apps, or use Lite (`bolo setup --lite`).

## Wrong words

- Add names and jargon to the **Dictionary**, or a replacement for a word Bolo keeps getting wrong (`this board → Bolo`).
- Speak a little slower and closer to the mic, and pause between sentences.
- Fix words before they're typed: click the word in the pop-up.
- Try the free online engine (`bolo key gsk_…`).

## "Done ✓ (offline)": the online engine isn't used

Bolo fell back to offline because of one of these:
- **No internet or DNS trouble.** Check with `curl -sI https://api.groq.com`.
- **Wrong key.** Groq keys start with `gsk_`. A key from **Grok** (xAI), which starts with `xai-`, won't work.
  Get one at <https://console.groq.com/keys>.
- **Free limit reached.** 2 hours of audio per hour. Bolo pauses online use for a while, then tries again.

`bolo status` shows `"online": {"error": …}` with the reason.

## The setup window says "checksum mismatch"

The download was damaged or changed, so Bolo refused to use it. Click **Try again**. If it keeps happening, your
network may be altering downloads (some captive portals do); try another network.

## The app doesn't start at all

- Run `bolo toggle` in a terminal and read the error.
- `.deb` install: if it says the Python environment is missing, reinstall with `sudo apt install --reinstall ./bolo_1.0.0_all.deb`
  while online.
- If you start Bolo from VS Code's built-in terminal installed as a snap, Bolo cleans up that terminal's environment itself.
  If GTK still crashes, start it from a normal terminal.

## Two Bolo buttons, or odd behaviour after an update

Only one Bolo can run at a time. Restart it with `bolo quit` (it starts again on the next dictation).

## Reporting a bug

Open an issue at <https://github.com/swayam555/bolo/issues> and include:
- your distribution and desktop (for example "Ubuntu 24.04, GNOME, Wayland");
- the last 40 lines of `~/.local/share/bolo/bolo.log`.

They contain your recent dictated text, so remove anything private.
