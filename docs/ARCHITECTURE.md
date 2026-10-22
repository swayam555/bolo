# How Bolo works

```
 shortcut / dock icon / floating button
          │  bolo toggle
          ▼
   bolo/cli.py ──unix socket──► bolo/daemon.py  (one background process, GTK under XWayland)
                                   │
   microphone ──► bolo/audio.py ───┤  pw-record (PipeWire) or arecord (ALSA/PulseAudio), 16 kHz float,
                                   │  DC-offset removal, level meter
                                   ▼
                       bolo/engine.py  StreamingSession
                         • Silero VAD: only speech reaches a model
                         • background voices much quieter than yours are muted
                         • live: the current sentence is re-decoded every 0.5 s → pop-up
                         • a pause ≥ 0.6 s freezes the sentence (never rewritten again)
                         • re-check queue (background, half the CPU threads):
                             English-looking or confidently English → Whisper small.en
                             pure Hindi → whisper-small-hindi, romanised, English words merged back
                         • online (Groq key): ~12 s groups → bolo/cloud.py
                             Whisper large-v3 (language per group) → gpt-oss-120b writes Hinglish
                             any failure → the offline text stays
                                   ▼
                       bolo/formatter.py  voice commands, delete commands, fillers, chat spelling,
                                          numbers as words, style, dictionary, snippets
                                   ▼
               bolo/editor.py (optional) ──► bolo/inject.py  types into the focused app
```

## Modules

| Module | Job |
| --- | --- |
| `cli.py` | the `bolo` command; starts the daemon if needed; first-run setup when no model is installed |
| `daemon.py` | the app: state machine (idle → listening → finishing/editing), IPC, wiring of all windows |
| `audio.py` | microphone capture (`capture_backend()` picks PipeWire or ALSA), level meter, test hook `BOLO_AUDIO_FILE` |
| `engine.py` | `Transcriber` (models, re-checks, English confidence), `StreamingSession` (sentence-by-sentence streaming, re-check queue, online groups), VAD helpers, text filters |
| `cloud.py` | Groq client (standard library only): transcription, the LLM format step, checks on the LLM's answer, key file |
| `romanize.py` | Devanagari → chat-style Roman letters with Hindi schwa deletion |
| `formatter.py` | everything between raw transcript and typed text |
| `inject.py` | typing: GNOME Mutter RemoteDesktop keysyms (no root, no prompt), then wtype/xdotool, then clipboard |
| `popup.py` | the live pop-up: override-redirect X11 window that never takes focus; click a word to edit |
| `editor.py` | the editor window (takes focus; Insert hands focus back and types) |
| `bubble.py` | the floating button |
| `hub.py` | the main window: history, dictionary, snippets, style, settings |
| `setup_window.py`, `models.py` | first run; pinned, SHA-256-verified model downloads with retries |
| `desktop.py`, `hotkey.py` | menu entries, start at login, the GNOME custom shortcut |
| `store.py`, `config.py` | SQLite (history, dictionary, snippets) and JSON settings |

## Design decisions

- **Typing on Wayland without root.** GNOME doesn't let apps fake key presses, and `ydotool` needs root. GNOME's own
  `org.gnome.Mutter.RemoteDesktop` D-Bus API, the one gnome-remote-desktop uses, accepts key events from the user's
  session without a prompt. Text with characters that have no key (₹, emoji) is pasted, and the clipboard is restored.
- **A pop-up that never steals focus.** It's an override-redirect window under XWayland, so clicks on ✓, ⧉ and ✕ don't move
  the keyboard focus. Only the editor takes focus, on purpose, and gives it back when it closes.
- **Toggle, not hold-to-talk.** Wayland gives apps no global key-release events, and GNOME custom shortcuts fire
  only on key press.
- **Sentence by sentence, like Wispr Flow.** A finished sentence is decoded once at full quality and frozen. Only the
  current sentence updates, so the text doesn't keep rewriting itself.
- **No invented text.** Only VAD-detected speech reaches the models. Lone noise words ("huh"), bracketed tags ("[Music]"),
  repetition loops and prompt echoes are dropped. The start chime plays *before* the mic opens.
- **Language per sentence.** The Hinglish model (Oriserve Swift) writes everything in Latin script. A sentence goes to
  the English model when its text looks English, or when the English model is confident and the text has at most
  one Hindi word. Pure-Hindi sentences go to the Hindi model and are romanised.
- **Online the way Wispr Flow does it** ([REVERSE-ENGINEERING.md](REVERSE-ENGINEERING.md)): cloud speech recognition, then an LLM
  format step that knows the language and the previous text. Bolo uses free services and keeps everything working offline.

## Speech models

| Name | Model | Size | Used for |
| --- | --- | --- | --- |
| `swift` | Oriserve Whisper-Hindi2Hinglish-Swift (whisper-base fine-tune), CTranslate2 int8 | 78 MB | live text and every sentence |
| `small.en` | OpenAI Whisper small.en (Systran CT2) | 464 MB | English sentences |
| `small-hindi` | Collabora whisper-small-hindi | 465 MB | pure-Hindi sentences |
| online | Whisper large-v3 + openai/gpt-oss-120b on Groq | — | with a key |

Model files are pinned to exact Hugging Face revisions and checked against SHA-256 sums in `bolo/models.py`. The `swift`
download is byte-identical to a local conversion of Oriserve's original weights.
