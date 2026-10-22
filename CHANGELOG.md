# Changelog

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
