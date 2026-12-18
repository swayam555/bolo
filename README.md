<p align="center">
  <img src="bolo/assets/bolo.svg" width="112" alt="Bolo logo">
</p>

<h1 align="center">Bolo</h1>

<p align="center">
  <b>Voice typing for Linux in Hindi, English and Hinglish.</b><br>
  Press a key, speak, and Bolo types it where your cursor is, in English letters.
</p>

<p align="center">
  <a href="https://github.com/swayam555/bolo/releases/latest">Download</a> ·
  <a href="docs/INSTALL.md">Install</a> ·
  <a href="docs/USER-GUIDE.md">User guide</a> ·
  <a href="docs/TROUBLESHOOTING.md">Troubleshooting</a> ·
  <a href="docs/ARCHITECTURE.md">How it works</a>
</p>

<p align="center">
  <img src="docs/images/popup.png" width="760" alt="The Bolo pop-up showing live text while speaking">
</p>

> You say *"तुम क्या कर रहे हो"* → Bolo types `Tum kya kar rahe ho?`
> You say *"मुझे कल की meeting के लिए presentation ready करनी है"* → `Mujhe kal ki meeting ke liye presentation ready karni hai`

Bolo is a free, open-source take on [Wispr Flow](https://wisprflow.ai) for Linux, which has no Linux version. It
works **offline** on your CPU, and can optionally use a **free online engine** (Groq) for a little more accuracy.

## Features

- **One key, anywhere.** Press **Ctrl+Super+Space** (Super is the Windows key), tap the floating Bolo button, or click the dock
  icon. Speak, then press it again: the text is typed into whatever app has the cursor (browser, chat, editor, terminal).
- **Hindi in English letters.** Hindi comes out as Hinglish (`kya kar rahe ho`), English stays English, and mixed sentences work.
- **Live pop-up.** Your words appear as you speak. The pop-up never takes the keyboard away from your app.
- **Fix before it's typed.** Click any word in the pop-up: Bolo stops and opens the text with the cursor on that word.
  Fix it, then press **Ctrl+Enter**.
- **Edit by voice.** "scratch that", "delete last word", "delete the word evening", "sab hata do", "new line", "press enter".
- **Built for Indian English.** English sentences are re-checked by an English model, which makes fewer mistakes on Indian accents.
- **Doesn't invent words.** Silence never reaches the speech model, and background voices much quieter than yours are ignored.
- **Read aloud (new).** Copy any text (a Claude or ChatGPT answer, an article) and press **Ctrl+Super+R**: Bolo reads it
  to you in an **Indian accent**, like an audiobook, in a floating player. Speed 0.5× to 2.5× (the voice keeps its pitch),
  ⟲ 5 s / 5 s ⟳, sentence by sentence, and the sentence being read is highlighted so you can follow along.
  Free, no key: Microsoft's Indian English voices online, or Kokoro offline.
- **Wispr Flow-style extras:** history with search, a personal dictionary ("wrong → right" fixes), text snippets, three
  writing styles and filler-word removal.

<p align="center">
  <img src="docs/images/editor.png" width="760" alt="The editor: click a word, fix it, press Insert">
</p>

## Install

**Ubuntu and Ubuntu-based systems** (tested on fresh Ubuntu 24.04 and 22.04; Linux Mint, Pop!_OS, Zorin and elementary
are built on these): download
[`bolo_1.0.0_all.deb`](https://github.com/swayam555/bolo/releases/latest) and run:

```bash
sudo apt install ./bolo_1.0.0_all.deb
```

Then open **Bolo** from your app menu. A setup window asks two things:
- **Standard** (about 1 GB, best offline accuracy) or **Lite** (about 80 MB);
- an optional free Groq key.

It then downloads the speech models and checks them against SHA-256 fingerprints.

**Fedora, Arch, openSUSE and others**: use pipx. See [docs/INSTALL.md](docs/INSTALL.md).

<p align="center">
  <img src="docs/images/setup.png" width="520" alt="First-run setup window">
</p>

## Quick start

| Do this | What happens |
| --- | --- |
| Press **Ctrl+Super+Space**, tap the floating button, or click the dock icon | The pop-up says *Listening*: start speaking |
| Press it again, or click **✓** | Bolo types the text where your cursor is |
| Click a word in the pop-up, or **✎** | The editor opens: fix it, then **Ctrl+Enter** |
| Click **✕** | Cancel; nothing is typed |
| Right-click the floating button, or open **Bolo Settings** | History, dictionary, snippets, style, settings |

Full details are in the [user guide](docs/USER-GUIDE.md).

## Accuracy

Share of words wrong on real recordings, so lower is better. Measured on 140 recordings:
- 40 Hindi speakers ([FLEURS](https://huggingface.co/datasets/google/fleurs));
- 40 Indian-English speakers ([Svarah](https://github.com/AI4Bharat/Svarah));
- 60 code-mixed Hinglish recordings ([MUCS 2021](https://www.openslr.org/104/)).

| | Hindi | Indian English | Hinglish |
| --- | --- | --- | --- |
| Offline (on your CPU) | 13.9% | 9.4% | 37.3% |
| With the free online engine | 12.8% | 10.9% | 33.9% |

Hindi is scored on the sound of the words, so `chahiye` and `chaahie` both count as right. The Hinglish recordings are
technical lectures cut mid-sentence, which makes them the hardest set. Method and history:
[docs/RESEARCH.md](docs/RESEARCH.md). Test plan: [docs/TESTING.md](docs/TESTING.md).

Online mostly helps Hindi and Hinglish. Its other benefit is that your laptop does far less work. Bolo works without it.

## Requirements

- Linux with GTK 3 and Python 3.10 or newer.
- A microphone, recorded through PipeWire or ALSA/PulseAudio.
- Typing into other apps: works out of the box on **GNOME** (Wayland or X11). Elsewhere, install `xdotool` (X11) or `wtype`
  (Sway, Hyprland); without them Bolo copies the text for you to paste.
- The Ctrl+Super+Space shortcut is set up automatically on GNOME. On other desktops, bind `bolo toggle` to a key yourself.
- About 1 GB of disk and 2 GB of free RAM while dictating for Standard; 80 MB of disk and about 1.2 GB of RAM for Lite.

## Privacy

**Offline (no key):** audio and text never leave your computer.

**Online (with a free Groq key):** the audio of each dictation, in ~12-second pieces, and its text are sent to
[Groq](https://groq.com) for transcription (Whisper large-v3) and formatting (gpt-oss-120b), under
[Groq's terms](https://groq.com/terms-of-use/). The live preview always stays on your computer.

**Read aloud:** with the online voices (default) the text you ask Bolo to read is sent to Microsoft's read-aloud service
(the one the Edge browser uses). Pick an offline voice (`bolo voice offline-f`, after `bolo setup --voice`) for
confidential text: then nothing leaves the computer.

Turn the online engine off in Settings, or remove the key with `bolo key`. History is stored only on your computer and
can be cleared in the app.

## Documentation

| | |
| --- | --- |
| [INSTALL.md](docs/INSTALL.md) | All install methods, uninstalling, updating |
| [USER-GUIDE.md](docs/USER-GUIDE.md) | Every feature, voice command and setting |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | When something doesn't work |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How Bolo works inside |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup, tests, building packages |
| [REVERSE-ENGINEERING.md](docs/REVERSE-ENGINEERING.md) | What was learned from Wispr Flow (behaviour only, no code copied) |
| [RESEARCH.md](docs/RESEARCH.md) · [TESTING.md](docs/TESTING.md) | Model choices, measurements, test results |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

## Credits

- **Speech models:**
  - [Oriserve Whisper-Hindi2Hinglish-Swift](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Swift) (Apache-2.0)
  - [OpenAI Whisper](https://github.com/openai/whisper) small.en via [Systran](https://huggingface.co/Systran) (MIT)
  - [Collabora whisper-small-hindi](https://huggingface.co/collabora/faster-whisper-small-hindi) (CC-BY-4.0)
- **Engine:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [Silero VAD](https://github.com/snakers4/silero-vad).
- **Online (optional):** [Groq](https://groq.com).
- **Read aloud:** [edge-tts](https://github.com/rany2/edge-tts) (LGPL-3.0) for Microsoft's online voices;
  [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0) via [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx)
  (MIT) with [eSpeak NG](https://github.com/espeak-ng/espeak-ng) (GPL-3.0, installed as a separate package) offline;
  GStreamer `scaletempo` for speed.
- **English word list:** SCOWL (see `bolo/assets/english-words.LICENSE`).
- **Ideas from:** [Handy](https://github.com/cjpais/Handy), [OpenWhispr](https://github.com/OpenWhispr/openwhispr), [VoiceInk](https://github.com/Beingpax/VoiceInk)
  and [whisper_streaming](https://github.com/ufal/whisper_streaming) ([docs/RESEARCH.md](docs/RESEARCH.md)).

Not affiliated with Wispr Flow, Groq, Microsoft or OpenAI.

## License

[MIT](LICENSE). The speech models keep their own licenses, listed above.
