# Changelog

## Unreleased

- **Read aloud.** Copy text and press **Ctrl+Super+R** (or right-click the floating button): Bolo reads it in an Indian
  accent in a floating audiobook-style player. Speed 0.5×–2.5× without the chipmunk effect (GStreamer scaletempo),
  ⟲ 5 s / 5 s ⟳, previous/next sentence, click a sentence to jump, seek bar, the current sentence highlighted. Playback
  starts after the first sentence while the rest is prepared in the background. Markdown (AI answers) is cleaned up
  for listening; code blocks are announced, not read. Voices: Microsoft's free Indian English voices (Neerja, Prabhat;
  no key; text goes to Microsoft) or offline Kokoro-82M (`bolo setup --voice`), used automatically when offline.
  Commands: `bolo read [FILE|-|--text T]`, `bolo player …`, `bolo voice`, `bolo hotkey read`.
  Default voice "janeman" (Swara, softer and lower), plus "professional"; Hindi (Devanagari) sentences are read by a
  native Hindi voice; default speed 2×. The player lets go of the speakers or Bluetooth earbuds when it finishes or
  has been paused for 3 s (an open, idle stream could leave Bluetooth earbuds silent for other apps until reconnected).
- **Shown as "Janeman AI".** Windows, menus and launchers use the new name; the command is still `bolo`.
- **Bolo stays out of screenshots.** `bolo screenshot [screen]` hides the floating button, pop-up, editor and settings,
  takes the shot with GNOME's tool and brings them back; `bolo stealth on|off` does just the hiding (Kunji uses it for the
  shortcut). Setting `hide_in_screenshots` (default on). Settings can no longer be changed by the mouse wheel, and a silent
  microphone is now named in the pop-up.
- **Google Gemini as an online engine (free key from aistudio.google.com).** Choose it in Settings or with
  `bolo engine gemini` / `bolo key gemini KEY`; Groq stays the default. One request turns audio straight into
  Roman-letter Hinglish. The free tier allows 3 requests a minute per model, so Bolo sends ~50 s groups and moves to
  the next model when one is limited; any failure falls back to the offline text. **Privacy: Google says it may use
  free-tier audio and text to improve its products. Use Groq (or turn online off) for anything confidential.**
- Fixed: opening Settings no longer rewrites the config file.
- **Online results that rewrite your words are dropped.** If the online text loses words the offline model clearly heard
  (the usual case: English inside a Hindi sentence turned into Hindi, or Hindi translated to English), Bolo keeps the
  offline text instead. Cost on read-aloud benchmark speech: about 0.2 points (19.2% to 19.4% wrong words); the case it
  fixes came from one real voice note, so treat the benefit as unproven.
- **Learns your words.** Fixes made in the editor become vocabulary (sent to the recogniser as a prompt); a mistake fixed
  twice becomes an automatic correction. `bolo learn WORD` / `bolo learn WRONG=RIGHT`.
- **Built-in term pack**: GitHub, WhatsApp, LinkedIn, UPI, PhonePe… spelled right (Settings → can be turned off).
- **Undo** button on the result pop-up, `bolo undo` and `bolo undo raw` (restore the untouched transcript).

## 1.0.0 (2026-10-22)

First public release.

**Dictation**
- Speak Hindi, English or Hinglish; Bolo types it in English letters wherever the cursor is.
- Start and stop with Ctrl+Super+Space (GNOME), the floating button or the dock icon.
- Live pop-up that never takes focus, with Copy, Edit, Cancel and Done buttons.
- Sentence-by-sentence streaming: finished sentences are frozen, and silence never reaches the model (no invented text).
- English sentences are re-checked by an English model (better on Indian accents). The English model is also used when it's
  confident even if the Hinglish text didn't look English (real Indian English: 10.5% → 9.4% wrong words).
- Pure-Hindi sentences are re-checked by a Hindi model during dictation (10-minute real session: 25.0% → 23.2% wrong words).
- Background voices much quieter than yours are ignored.

**Editing**
- Click any word in the pop-up, or ✎, to stop and fix the text in an editor, then Ctrl+Enter to type it.
- An *Edit before typing* setting opens the editor every time.
- Voice commands: new line, new paragraph, press enter. Voice edits: scratch that, delete last (N) words, delete the
  word X, start over, and the Hindi forms (ye hata do, aakhiri shabd hatao, sab hata do…).

**Online engine (optional)**
- With a free Groq key: Whisper large-v3 plus gpt-oss-120b, with the language chosen per ~12 s group (as in Wispr Flow).
  About 10% fewer wrong words for Hindi and Hinglish on real recordings.
- Falls back to offline on any failure: no internet, a wrong key, or the free limit reached.

**Packaging**
- `.deb` for Ubuntu and Ubuntu-based systems (tested on fresh Ubuntu 24.04 and 22.04), and a wheel for pipx.
- First-run setup window: Standard (~1 GB) or Lite (~80 MB), optional key, start at login, shortcut.
- Models pinned to exact revisions and checked by SHA-256; downloads retry on network errors.
- Microphone through PipeWire, or ALSA on PulseAudio systems.
- Hub window with history, dictionary, snippets, styles and settings.
