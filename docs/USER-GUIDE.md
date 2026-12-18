# Bolo user guide

- [Dictating](#dictating)
- [The pop-up](#the-pop-up)
- [Fixing text before it's typed](#fixing-text-before-its-typed)
- [Voice commands](#voice-commands)
- [Hindi, English and Hinglish](#hindi-english-and-hinglish)
- [Dictionary and snippets](#dictionary-and-snippets)
- [Styles](#styles)
- [Settings](#settings)
- [The online engine](#the-online-engine)
- [Command line](#command-line)

## Dictating

1. Put the cursor where the text should go: a chat box, an email, a document, a terminal.
2. Start Bolo, any of these ways:
   - press **Ctrl+Super+Space**. Super is the key with the Windows logo, between Ctrl and Alt;
   - tap the floating **Bolo button**;
   - click the Bolo icon in the dock.
3. Speak naturally, in Hindi, English or both. Pause whenever you like; nothing is typed until you finish.
4. Finish: press the shortcut again, tap the button again, or click **✓** in the pop-up.

Bolo types the text where your cursor is. Your app keeps the keyboard focus the whole time, so you can keep typing straight away.

Tips:
- Speak at a normal volume, about an arm's length from the laptop mic. Quiet voices in the background (a TV, people
  nearby) are ignored on purpose.
- You don't have to speak in short bursts. Bolo works sentence by sentence and has been tested for 30 minutes non-stop.
- After you stop, the text arrives in about 1–5 seconds. Bolo is finishing a last accuracy check.

## The pop-up

<img src="images/popup.png" width="760" alt="The pop-up while listening">

| Part | What it does |
| --- | --- |
| Red bars | your microphone level. If they don't move, Bolo can't hear you (see [Troubleshooting](TROUBLESHOOTING.md)) |
| *Listening* / *Writing…* / *Done ✓* | what Bolo is doing. *Done ✓ (offline)* means the online engine failed and the offline text was used |
| **⧉** | copy the text, while speaking or after |
| **✎** | stop and open the text in the editor |
| **✕** | cancel; nothing is typed. After a result it just closes the pop-up |
| **✓** | finish and type |

Long text scrolls. Scroll up to read; the pop-up stops following new words until you scroll back down.
Hovering over a finished result keeps it open.

### The floating button

Tap it to start or stop. Drag it anywhere; it stays where you leave it. Right-click it for a menu: *Read copied text
aloud*, *Show the player*, or *Open Bolo* (history, dictionary, settings). Turn it off in Settings → *Floating Bolo button*.

## Fixing text before it's typed

<img src="images/editor.png" width="760" alt="The editor">

**Click any word** in the pop-up while you speak, or click **✎**. Bolo stops listening and opens the text in the editor,
with the cursor on the word you clicked.

- Fix anything with the keyboard: arrows, Backspace, select and retype.
- **Ctrl+Enter** or **Insert**: the editor closes, your app gets the focus back, and the fixed text is typed there.
- **Esc** or **Cancel**: nothing is typed.
- **Copy**: copy the text without typing it.

Want to review every dictation? Turn on Settings → **Edit before typing**: the editor opens every time you stop.

You can also click a word in a finished result. It opens in the editor with a **Type it** button, which types it again at the cursor.

## Voice commands

| Say | Result |
| --- | --- |
| "new line" · "next line" · "nayi line" | line break (typed as Shift+Enter, so chat apps don't send early) |
| "new paragraph" | blank line |
| "… press enter" (at the very end) | types the text, then presses Enter (sends the message in chat apps) |

Fix mistakes while speaking. The pop-up shows the effect right away:

| Say | Result |
| --- | --- |
| "scratch that" · "delete last sentence" · "ye hata do" · "isko hatao" | removes the previous sentence |
| "delete last word" · "delete last 3 words" · "aakhiri shabd hatao" · "aakhiri do shabd hatao" | removes the last word(s) |
| "delete the word evening" · "delete the words and Amit" | removes exactly those words (the last time you said them) |
| "delete everything" · "start over" · "sab hata do" | clears everything said so far |

Example: *"Meeting is at 5 in the evening. Delete the word evening, morning."* → `Meeting is at 5 in the morning`

Ordinary sentences are left alone: "please delete that file" and "start over the weekend" are typed as you said them.
Voice commands can be turned off in the Style page.

## Hindi, English and Hinglish

- **Hindi** is written in English letters, the way people type in chat: `mujhe kal jaana hai`, `kya scene hai`.
- **English** stays English. Sentences that sound English are re-checked by a dedicated English model, which handles
  Indian accents better.
- **Mixed sentences** keep each word in its own language: `Kal ki meeting ka agenda bhej do please`.
- **Chat spelling:** careful spellings (mainne, kyonki, chaahie) become common chat spellings (maine, kyunki, chahiye).
  Turn this off in Style.
- **Numbers:** small numbers are written as words in the sentence's language ("bank ke liye **do**", "I said **one**").
  Times, money and big numbers stay digits (5:30, ₹500, 2024).

## Dictionary and snippets

Open Bolo's window (right-click the floating button, or **Bolo Settings** in the app menu).

**Dictionary**
- Add **names and jargon** you use (your name, your company, "Kubernetes"). Bolo listens for them.
- Add **replacements** for words it keeps getting wrong: *wrong → right*, for example `this board → Bolo`.

**Bolo learns your words.** When you fix a word in the editor (click a word in the pop-up, or ✎), Bolo remembers
the right spelling and tells the recogniser about it from the next dictation on. Fix the same mistake twice
(`cloud and cold → Claude Code`) and Bolo corrects it by itself. You can also teach words from a terminal:
`bolo learn Shreya`, or `bolo learn "cloud code=Claude Code"`. A built-in pack spells common tech and brand
words (GitHub, WhatsApp, LinkedIn, UPI, PhonePe…) right; turn it off in Settings.

**Undo.** The ↶ button on the result pop-up (or `bolo undo`) erases what was just typed; `bolo undo raw` swaps it for
the untouched transcript. It works for 5 minutes after a dictation, and not for one that ended with Enter.

**Snippets.** Say a trigger, get the full text: say "my address" and Bolo types your whole address.

## Online engines and privacy

| Engine | Set with | Notes |
| --- | --- | --- |
| Groq (default) | `bolo key gsk_…` | Whisper large-v3 plus an LLM step |
| Google Gemini | `bolo key gemini KEY`, then `bolo engine gemini` | One request, fastest. **Google may use free-tier audio and text to improve its products.** Free tier: 3 requests/min per model |
| Off | Settings → Online accuracy | Everything stays on this computer |

## Read aloud

Bolo can also do the opposite of dictation: it reads text to you, in an Indian accent, like an audiobook. Useful for
long AI answers: listen at 1.5× or 2× while your eyes follow the text.

1. Copy the text (Ctrl+C, or the copy button under a Claude/ChatGPT answer).
2. Press **Ctrl+Super+R**. The player appears and starts reading. Press it again to pause or resume; copy something
   new and press it to start over with the new text.

Other ways in: right-click the floating button → *Read copied text aloud*; the 📋 button in the player; Bolo's window →
*Read aloud* (paste text and press *Read this*); or the terminal: `bolo read` (clipboard), `bolo read notes.md`,
`some-command | bolo read -`, `bolo read --text "hello"`.

The player floats above other windows and never takes the keyboard from the app you are in. Drag it by its top row.

| Control | What it does |
| --- | --- |
| ⏸ / ▶ | Pause / play (↻ at the end starts again) |
| ⟲ 5 · 5 ⟳ | Back / forward 5 seconds |
| ⏮ · ⏭ | Start of this sentence (press twice: the one before) / next sentence |
| − · + | Speed 0.5×, 0.75×, 1×, 1.25×, 1.5×, 1.75×, 2×, 2.25×, 2.5×. The voice keeps its normal pitch. Remembered. |
| Click a sentence | Start reading from there |
| Bar | Click or drag to jump; the lighter part is audio already prepared |
| 📋 | Read what is on the clipboard now |
| ✕ | Stop and close |

From the terminal: `bolo player pause|play|toggle|back [S]|forward [S]|faster|slower|speed 1.75|next|prev|close|status`.

**What is read.** Markdown is cleaned up: headings and list items get a pause, `**bold**` and `code` marks are dropped,
tables are read row by row, links are read by their text and bare URLs as "link to github.com", emoji are skipped, and
code blocks are announced ("bash code, 12 lines, skipped") instead of being read symbol by symbol. Hindi in Devanagari is
read by a Hindi voice; Hinglish in English letters is read by the Indian English voice.

**Voices** (Bolo window → *Read aloud*, or `bolo voice NAME`):

| Voice | | |
| --- | --- | --- |
| `neerja` (default) | Indian English, female | Online, free, no key. Best quality; Hinglish reads naturally |
| `prabhat` | Indian English, male | Online, free, no key |
| `offline-f`, `offline-m` | Kokoro-82M with its Hindi voices | Nothing leaves the computer. Download once: `bolo setup --voice` (115 MB). About 1.7× faster than real time on a laptop CPU, so above ~1.5× the player may pause briefly to catch up. Romanised Hinglish sounds less natural |

The online voices are Microsoft's read-aloud service (the one Edge uses): **the text is sent to Microsoft**. Use an
offline voice for confidential text. If the internet is down and the offline voice is installed, Bolo switches to it
by itself and says so in the player.

Change the shortcut in Bolo's window → *Read aloud*, or `bolo hotkey read '<Control><Alt>r'`.

## Screenshots

GNOME cannot leave one window out of a screenshot, so Bolo hides its own button and windows while one is taken.
The read-aloud player is hidden too. `bolo screenshot` (or `bolo screenshot screen`) does it; if you use Kunji, its screenshot shortcut asks Bolo to hide.
Turn it off with `hide_in_screenshots` in the config.

## Styles

| Style | Example |
| --- | --- |
| Casual (default) | `Kal milte hain` (sentence capitals, no full stop on one-line messages) |
| Formal | `Kal milte hain.` (always ends with punctuation) |
| Very casual | `kal milte hain` (all lower case) |

The Style page also has: remove filler words (um, uh, hmm), chat spelling, numbers as words, voice commands and
a space after each dictation.

## Settings

<img src="images/settings.png" width="640" alt="Settings page">

| Setting | What it does |
| --- | --- |
| Online accuracy (free, Groq) / Groq key | the [online engine](#the-online-engine) |
| Shortcut | change Ctrl+Super+Space (GNOME format, for example `<Control><Alt>d`) |
| How to insert | **Type it** (works everywhere, also terminals), **Paste it** (Ctrl+V), or **Only copy** |
| Indian-accent English | re-check English sentences with the English model: Best / Faster / Off |
| Hindi accuracy | re-check pure Hindi sentences with the Hindi model. **Off** gives faster results (about 2 s instead of 4 s after you stop) |
| Microphone | which mic to use (PipeWire systems) |
| Auto-stop after silence | stop by itself after this many seconds of silence (0 = never) |
| Floating Bolo button | show or hide the button |
| Ignore background voices | ignore speech much quieter than your voice |
| Start/stop sounds | short chimes |
| Live text while speaking | turn off to save CPU on slow computers |
| Edit before typing | always open the editor when you stop |

## The online engine

With a free Groq key (see [INSTALL.md](INSTALL.md#the-free-online-engine-optional)), Bolo works like this:
- The live text in the pop-up still comes from your computer.
- Each ~12 seconds of finished speech goes to Whisper large-v3, and Hindi parts are written in English letters by an open AI model.
- The online result replaces the offline text for those sentences.

If anything fails (no internet, a wrong key, the free limit used up), Bolo keeps the offline text and the pop-up says
*Done ✓ (offline)*. Nothing is lost.

What is sent: the audio of your dictation and its offline text, plus your dictionary words as hints. Nothing is sent without a key.

## Command line

```
bolo toggle | start | stop | cancel     control dictation (bind "bolo toggle" to any key)
bolo edit                                stop and open the text in the editor
bolo hub [home|dictionary|snippets|style|settings]
bolo hub close                           close Bolo's window
bolo bubble on|off                       show or hide the floating button
bolo status                              state as JSON (for scripts)
bolo transcribe file.wav                 transcribe a 16 kHz wav file and print the text
bolo setup [--lite]                      download the speech models
bolo key gsk_…                           save a Groq key (bolo key: remove it)
bolo hotkey '<Control><Alt>d'            change the shortcut (GNOME)
bolo quit                                stop Bolo in the background
```
