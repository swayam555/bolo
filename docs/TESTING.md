# Testing

```bash
.venv/bin/python -m pytest -q tests/test_formatter.py tests/test_engine.py   # 20 tests, ~35 s, safe
tests/run_e2e.sh                                                               # 14 tests, types for real
```

`run_e2e.sh` really types. It opens its own text window and sends key events to whatever has focus.
Safeguards: it waits until nobody has touched the keyboard or mouse for 20 s, it cancels instead
of typing if real input happens while listening, and it refuses to type unless its own window still has
focus. Even so, don't use the computer while it runs.

## Test audio (`tests/fixtures/`)

| Clip | Content | Source |
| --- | --- | --- |
| `tum.wav` | "तुम क्या कर रहे हो" (your example) | Google TTS |
| `mixed.wav` | Hindi plus English words in one sentence | Google TTS |
| `english.wav` | plain English | Google TTS |
| `long.wav` | 12 s of Hindi narration | Google TTS |
| `cmd.wav` | "Hello team, new line, the build is ready. Press enter." | Google TTS |
| `helmet.wav` | real recorded Hindi speech | Oriserve model card sample (Apache-2.0) |
| `marathon.wav` | 47 s, five clips joined | built from the above |

## What is covered

**Editing commands (7 tests, plus 8 spoken clips through the real model).** "scratch that", "delete last word / N words",
"delete the word(s) X", "delete everything / start over", and the Hindi forms "ye hata do", "isko hatao", "aakhiri (do) shabd hatao",
"sab hata do". Ordinary sentences such as "please delete that file" and "start over the weekend" are left alone.

**Formatter (8 tests).** Hinglish stays in Latin script. Chat spelling, including the context rule "ke lie" → "ke liye" that leaves English "lie" alone. Fillers removed, without touching words like "umbrella". The three styles. Voice commands. Dictionary replacements. Snippets, both standalone and inline. Spacing.

**Engine (12 tests, real model).**
- Your phrase gives exactly `tum kya kar rahe ho`.
- All output is Latin script.
- Code-mixed and English sentences come out right.
- Silence and noise produce nothing (no "Thank you." hallucinations).
- The 47 s clip keeps words from the start, the middle and the end.
- The streaming session shows a live preview and moves its window forward on long audio.
- DC-offset mic handling works, and the model is thread-safe.

**End to end (19 tests: real daemon, pop-up, keystrokes, GNOME).**
1. The phrase is typed into a focused Wayland window. The live preview showed the words first, and focus was never lost.
2. Toggling twice works, which is the shortcut and icon behaviour.
3. "new line" becomes a line break and "press enter" presses Return.
4. Cancel types nothing.
5. Silence types nothing and is recorded as `no_text`.
6. A Unicode snippet (`Café ☕`) is pasted with Ctrl+V, the old clipboard is restored, and focus never moves.
7. Auto-stop after silence works.
8. **A real mouse click on ✓** types the text, and focus stays in the target window.
9. History rows and the Hub window work.
10. **The real GNOME shortcut** works: Ctrl+Super+Space is pressed as key events, gnome-settings-daemon runs `bolo toggle`, and the text is typed.
11. **The dock launcher** works: `bolo.desktop` is launched the way the dock does it, twice, and the text is typed.
12. **Tapping the floating button** with the real pointer starts dictation, and tapping it again types the text. Focus stays in the target.
13. **Dragging the floating button** moves it and does not start dictation. The position is saved and survives a restart.
14. **The ⧉ Copy button**, clicked with the real pointer, puts the text on the clipboard, and the result stays open while the pointer is over it.

Visual check: screenshots of the pop-up's listening, writing and done states and of the Hub pages were captured with `bolo snap` and reviewed.

## Round 7 (2026-10-21): online engine, editor, packages

**Online engine (12 tests, `tests/test_cloud.py`, against `tests/fake_groq.py`, a scripted stand-in for Groq).**
- Hindi audio goes to Whisper large-v3 with `language=hi` and the dictionary as prompt, then to the LLM, which receives Whisper's text and the dictionary.
- English skips the LLM.
- An LLM "answer" instead of a transcript is rejected and romanised locally.
- **429 (free limit), 401 (bad key), 500 and no internet all keep the offline text**, and Bolo stops asking until the limit resets.
- Silence never reaches the network.
- A 47 s dictation goes out as 2–4 requests, not one per sentence.
- The key file is private (0600).

**Editor (3 end-to-end tests, real pointer and keyboard in the invisible GNOME session).**
- ✎ while speaking, then select all with the keyboard, type new words and press Ctrl+Enter. Only the edited text lands in the app, and focus comes back to it.
- Clicking the third word of the live text puts the cursor exactly there.
- Esc types nothing.

**First run (2 end-to-end tests, temporary HOME and in-memory GNOME settings).**
- With no model, `bolo toggle` opens the setup window. Real clicks pick Lite, untick the shortcut and click Download.
- The model comes from a local stand-in for Hugging Face and is SHA-256 verified. Lite doesn't fetch the big models.
- Menu entries and start-at-login are written. The original toggle then starts a dictation that is typed.
- **A damaged download is refused** ("checksum mismatch", *Try again*), and nothing is installed.

**Clean-system installs (`tests/package/clean_install.sh`).** Run on Ubuntu's official base image in a user namespace (no root, no Docker):
- `apt install ./bolo_1.0.0_all.deb` resolves the dependencies and installs the hash-pinned Python libraries.
- `bolo setup --lite` downloads and verifies the model.
- `bolo transcribe` gives `Tum kya kar rahe ho?` and the English test sentence.
- `apt remove` deletes the private environment.

Passed on **Ubuntu 24.04.5** (Python 3.12) and **Ubuntu 22.04.5** (Python 3.10). The wheel was also installed into a clean virtualenv and transcribed correctly.

**Portability bug found and fixed:** English detection read `/usr/share/dict/words`, which many fresh installs lack.
Every sentence would then have looked non-English. A SCOWL word list now ships inside Bolo.

**Online in the real app (2 end-to-end tests, fake Groq).** A dictation is typed with the online text (`engine: online`).
With the free limit reached (429), the offline text is typed and the pop-up says "Done ✓ (offline)".

**Real-time 10-minute sessions (seed 21: real Hindi, Hinglish and Indian English with silences and room noise), final code:**

| Engine | Wrong words | Wait after stop | Peak memory | Online requests |
| --- | --- | --- | --- | --- |
| offline, without the Hindi re-check (old behaviour) | 25.0% | 2.0 s | 1.2 GB | – |
| **offline (shipped)** | **23.8%** | 4.4 s | 1.9 GB | – |
| online (Groq key) | 23.3% | 4.0 s | 1.2 GB | 33 sent, 0 failed |

"Words invented in silence" counted a few words in these runs. Each was checked by replaying the audio (`hallu_probe.py`). Every one was
real speech, either a recording whose reference transcript is cut short ("…adhik jaankaari ke lie") or a re-checked
sentence arriving during the next pause. Silence itself produced no text.

**Bugs found this round and fixed:**
- **Hindi re-check almost never ran during dictation.** Only English-looking sentences were queued. Fixed as above.
- **The last words were re-checked before the wait limit started**, making the wait after stopping up to 11 s. They now share the 3 s limit.
- **Re-check models slowed the live text.** The pop-up size test showed it. They now use half the threads.
- **A doubled "??"** appeared when a lone "?" was decoded as a separate last piece. The formatter now merges doubled end punctuation.
- **LLM typographic characters** (non-breaking hyphens, curly quotes) would have gone through the paste path. They are now plain ASCII.
- **`last_error`** wasn't cleared after a successful online request.
- **An end-to-end focus hand-off was flaky.** The Hub is now closed with `bolo hub close`.

Network note: during testing the local router's DNS failed several times for a few minutes. The online engine
used the offline text each time, as designed.

Full suite at release (1.0.0): **66 unit tests and 27 end-to-end tests pass**, and the `.deb` installs and works on fresh Ubuntu 24.04 and 22.04.

## Final verification (2026-10-21)

Run on the final code with `tests/long/final_runs.sh`, `tests/long/finish_queue.sh` and `tests/run_isolated.sh`.
- Unit tests: 47 pass (formatter, Hindi/romaniser, engine with the real models).
- End to end: 19 pass, inside the invisible GNOME session.

All long runs play in real time with gaps of silence and room noise in between:

| Run | Wrong words | Invented in silence | Text ready after stop | Peak memory |
| --- | --- | --- | --- | --- |
| 10 min real speech (FLEURS Hindi + Svarah Indian English), seed 21 | 21.1% | 0 | 0.5 s | 948 MB |
| 10 min real speech, seed 33 | 21.2% | 0 | 4.9 s | 928 MB |
| 10 min real speech incl. 21 real Hinglish clips (MUCS), seed 45 | 25.5% | 0 | 0.7 s | 1.4 GB |
| 10 min synthetic dictation (vs clean transcript) | 1.4% | 0 | 2.2 s | 911 MB |
| 15 min synthetic | 1.7% | 0 | 1.8 s | 936 MB |
| 20 min synthetic | 1.6% | 0 | 2.4 s | 947 MB |
| 30 min synthetic | 1.4% | 0 | 1.1 s | 1.0 GB |

Real code-mixed Hinglish (150 MUCS recordings, mostly technical tutorials): 42.2% wrong words with the Hinglish model alone,
42.5% with the English and Hindi re-checks. The re-checks neither help nor hurt mixed speech; they only help pure English and pure Hindi.

## Bugs found by testing (all fixed)

1. GTK crashed when started from VS Code's snap terminal. The launcher now restores the `*_VSCODE_SNAP_ORIG` environment.
2. This laptop's mic carries a DC offset of about 0.126, so raw RMS meant nothing. Bolo now removes DC before level and speech detection.
3. `pw-record --format s16` to stdout actually wrote f32. Bolo now asks for f32 explicitly.
4. The Hinglish model emits **no timestamps**, so segment-based streaming never committed and Whisper would cut words at 30 s. Bolo now splits at the quietest pause.
5. The level meter was invisible because `python3-gi-cairo` is missing. It was rebuilt from plain GTK widgets.
6. **`wl-copy` / `wl-paste` steal keyboard focus for a moment on GNOME**, which could send Ctrl+V to the wrong window. The daemon now owns the clipboard through GTK, so there is no focus change. Covered by test 6.
7. Formatter issues: a stray comma after a removed filler, "I" lower-cased in very casual style, and "new paragraph" swallowing the full stop before it.
8. The live preview showed raw spelling ("lie") while the final text said "liye". The preview now uses the same formatter.
9. The shortcut conflict check matched substrings (`<Super>space` inside `<Control><Super>space`). It now compares exactly.
10. **Leftover test copies and duplicate Bolos.** A screenshot-test copy (playing a recorded clip as its "mic") was left running, and the user tapped its button.
    A 2 s ping timeout could also start a second Bolo. Now an exclusive lock allows exactly one Bolo per socket, the launcher never
    starts a second one because the first is slow, and every visual test stops its copy on exit. Covered by `test_only_one_bolo_can_run`.
11. **faster-whisper `hotwords` made this model return nothing** for some audio windows. The live text flickered back to the placeholder,
    and a final transcript could be lost. Dictionary words are now passed as a prompt (0 empty results out of 64 test windows),
    an empty live decode never wipes text already shown, and the final pass falls back to the last live text.
12. A phrase delete left the deleted word's full stop behind ("in the. Morning"), and "remove the words" in ordinary speech was half-eaten.
    If the named words weren't said earlier, the phrase is now kept as normal text.
13. The shortcut test failed in the invisible session: gsd-media-keys asks for the keyring before running a shortcut, and the test
    bus had none, so it waited out a 25 s D-Bus timeout. The test session now runs its own keyring (shortcut to listening: 0.1 s).

## Read aloud (2026-12-18)

```bash
.venv/bin/python -m pytest -q tests/test_reader.py                       # 23 tests, ~30 s, no screen, no internet
BOLO_TTS_REAL=1 .venv/bin/python -m pytest -q tests/test_reader.py -k real  # 5 more: real voices (internet + Kokoro)
tests/run_isolated.sh tests/test_reader_e2e.py                          # 14 tests in the invisible GNOME session
tests/run_isolated.sh tests/test_shortcut_e2e.py                        # includes the real Ctrl+Super+R
```

- Player tests play through a real GStreamer pipeline into `fakesink sync=true`, so timing is real: at 0.5×, 1.5× and
  2.5× the position advances at that rate (±0.15), pause holds it, ±5 s lands within 0.05 s, the end replays.
- When the voice is slower than playback (simulated: 1 s per sentence at 2.5×) the player pauses ("loading…") and
  resumes; it never plays past the audio that exists. Seeking beyond prepared audio waits and then goes there.
- Pitch: the player's own output recorded at 1× and 2× with the real Neerja voice: 2× is half as long, median pitch
  the same (266.7 vs 262.3 Hz; the threshold is 8%).
- Intelligibility: real output transcribed back with Whisper small.en: Neerja 13.6% wrong words at 1× and at 2×, Kokoro
  6.8% (most "errors" are names: "Swayam", "Bolo", and "48" for "forty eight"). Hinglish through the Hinglish model:
  Neerja word-perfect; Kokoro garbles romanised Hinglish (Devanagari is fine).
- End to end, with real pointer clicks: speed buttons (and the 0.5×/2.5× limits), pause/play, ⟲/⟳, ⏮/⏭, clicking a
  sentence, the seek bar, dragging (position saved), 📋, the bubble's right-click menu, `bolo read` toggling, stealth,
  close, the Read aloud page, and the real online voice to the end at 2.5×. The app being typed into never loses focus.
- First audio: ~1.5–3 s online, ~4 s offline (model load included).

Found by these tests: the bubble's menu never opened (GTK needs the right-click event to anchor a menu); `TextView`
overrides `get_window()`; very short sentences ("Ok.") are merged into the next one, and are not merged across a
Hindi/English script change.

## Real use

The user's first real dictation (2026-10-20) was 123 s of mixed Hindi and English through the laptop mic, and it was transcribed and typed correctly.
Their feedback (a floating bubble, scrollable text, a Copy button, a better logo) was implemented and is covered by tests 12–14.

Not automated: a physical click on the dock icon. The same `.desktop` launch was tested with `gio launch`.
