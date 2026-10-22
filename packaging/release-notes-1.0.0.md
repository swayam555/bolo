**Voice typing for Linux in Hindi, English and Hinglish.** Press Ctrl+Super+Space, speak, and Bolo types it wherever your
cursor is, in English letters: *"तुम क्या कर रहे हो"* → `Tum kya kar rahe ho?`

![Bolo pop-up](https://raw.githubusercontent.com/swayam555/bolo/main/docs/images/popup.png)

## Install

**Ubuntu and Ubuntu-based systems** (Linux Mint, Pop!_OS, Zorin, elementary). Tested on fresh Ubuntu 24.04 and 22.04:

```bash
sudo apt install ./bolo_1.0.0_all.deb
```

Then open **Bolo** from the app menu. A setup window downloads the speech models: Standard (~1 GB) or Lite (~80 MB).

**Fedora, Arch and others:** `pipx install --system-site-packages ./bolo_dictation-1.0.0-py3-none-any.whl`, then
`bolo setup`. See the [install guide](https://github.com/swayam555/bolo/blob/main/docs/INSTALL.md).

## Highlights

- Works **offline** on your CPU. An optional **free online engine** (Groq: Whisper large-v3 plus gpt-oss-120b) gives about 10% fewer
  wrong words for Hindi and Hinglish, and falls back to offline on any failure.
- A **live pop-up** that never takes the keyboard from your app.
- **Click any word** to fix it before it's typed.
- **Voice commands** in English and Hindi: "new line", "scratch that", "delete the word X", "sab hata do", "press enter".
- **Built for Indian English and Hinglish:** an English re-check model, a Hindi re-check model, chat-style spelling, and small numbers as words.
- History, a personal dictionary, snippets and styles.

Full list: [CHANGELOG](https://github.com/swayam555/bolo/blob/main/CHANGELOG.md) ·
[User guide](https://github.com/swayam555/bolo/blob/main/docs/USER-GUIDE.md) ·
[Troubleshooting](https://github.com/swayam555/bolo/blob/main/docs/TROUBLESHOOTING.md)

## Files

| File | For |
| --- | --- |
| `bolo_1.0.0_all.deb` | Ubuntu, Linux Mint, Pop!_OS, Zorin, elementary |
| `bolo_dictation-1.0.0-py3-none-any.whl` | pipx on any distribution |
| `bolo_dictation-1.0.0.tar.gz` | source distribution |
| `SHA256SUMS.txt` | checksums: `sha256sum -c SHA256SUMS.txt --ignore-missing` |

The `.deb` installs Bolo's Python libraries from a hash-pinned lock file during installation, so that step needs internet.
Speech models come from Hugging Face, pinned to exact revisions and checked against SHA-256 sums.

**Known limits**
- Automatic typing is tested on GNOME (Wayland and X11). Other desktops need `xdotool` or `wtype`, or use paste mode.
- Hinglish technical speech is the hardest case (~34–37% wrong words on lecture recordings), so check before sending.
