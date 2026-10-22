# Installing Bolo

There are three ways to install. All three install the same app; pick the one that fits your system.

| Your system | Use |
| --- | --- |
| Ubuntu, Linux Mint, Pop!_OS, Zorin, elementary (and other Ubuntu-based systems) | [the .deb package](#1-deb-package-ubuntu-and-ubuntu-based) |
| Fedora, Arch, openSUSE, others | [pipx](#2-pipx-any-distribution) |
| You want to change the code | [from source](#3-from-source) |

The `.deb` was tested by installing it on fresh Ubuntu 24.04.5 and 22.04.5 systems (see [TESTING.md](TESTING.md)).

## 1. .deb package (Ubuntu and Ubuntu-based)

1. Download `bolo_1.0.0_all.deb` from the [latest release](https://github.com/swayam555/bolo/releases/latest).
2. Optionally, check the download against `SHA256SUMS.txt` from the same release:
   ```bash
   sha256sum -c SHA256SUMS.txt --ignore-missing
   ```
3. Install it. apt also installs what Bolo needs (Python, GTK, audio tools):
   ```bash
   sudo apt install ./bolo_1.0.0_all.deb
   ```
   This step needs internet: it installs Bolo's Python libraries (faster-whisper, CTranslate2, ONNX Runtime) into
   a private folder, `/usr/lib/bolo/venv`. They are pinned to exact versions and checked by hash.
4. Open **Bolo** from the app menu. The setup window appears once:
   - **Standard** (about 1 GB): the Hinglish model plus English and Hindi re-check models. Best offline accuracy.
   - **Lite** (about 80 MB): the Hinglish model only. Good with the free online engine, or on small disks.
   - **Groq key** (optional): see [the online engine](#the-free-online-engine-optional).
   - **Start Bolo when I log in** and **Use the shortcut Ctrl+Super+Space** (GNOME).
5. Click **Download and start**. When it finishes, Bolo is listening for the first time: speak, then press the shortcut again.

## 2. pipx (any distribution)

Bolo uses your system's GTK, so install GTK's Python bindings and an audio tool first:

| Distribution | Command |
| --- | --- |
| Fedora | `sudo dnf install pipx python3-gobject gtk3 pipewire-utils` |
| Arch / Manjaro | `sudo pacman -S python-pipx python-gobject gtk3 pipewire` |
| openSUSE | `sudo zypper install python3-pipx python3-gobject-Gdk typelib-1_0-Gtk-3_0 pipewire-tools` |
| Debian / Ubuntu | `sudo apt install pipx python3-gi gir1.2-gtk-3.0 pipewire-bin` |

Then install Bolo from the wheel file in the [latest release](https://github.com/swayam555/bolo/releases/latest):

```bash
pipx install --system-site-packages ./bolo_dictation-1.0.0-py3-none-any.whl
bolo setup            # downloads the speech models (add --lite for the 80 MB version)
bolo hotkey           # GNOME only: sets Ctrl+Super+Space
bolo toggle           # start your first dictation
```

`--system-site-packages` lets Bolo use the GTK bindings installed by your distribution. `bolo setup` also adds Bolo to
your app menu.

Only the Ubuntu `.deb` was tested on fresh systems. The pipx route uses the same code and was tested in a clean
virtual environment on Ubuntu 24.04. Package names on other distributions are from their package lists. If one
differs, please [open an issue](https://github.com/swayam555/bolo/issues).

## 3. From source

```bash
git clone https://github.com/swayam555/bolo.git
cd bolo
./install.sh            # or: ./install.sh --lite
```

This needs no sudo unless system packages are missing; it will tell you what to install. It creates `.venv`, downloads
the models, installs the menu entries and dock icon, sets the shortcut and starts Bolo at login.

## The free online engine (optional)

With a free key from [Groq](https://console.groq.com/keys), Bolo also sends your speech to OpenAI's Whisper
large-v3 running on Groq, plus an open AI model that writes Hindi in English letters. Results
([RESEARCH.md](RESEARCH.md)):
- about 10% fewer wrong words for Hindi and Hinglish;
- much less work for your laptop's CPU.

1. Go to <https://console.groq.com/keys>. That's **Groq** with a **q**, not Grok. Sign in, then click **Create API Key**. No card is needed.
2. The key starts with `gsk_`. Save it in Bolo Settings → **Groq key** → Save, or in a terminal:
   ```bash
   bolo key gsk_your_key_here
   ```
3. That's it. The next dictation uses it. If the internet, the key or the free limit fails, Bolo uses its offline text.

The free plan currently allows 2 hours of audio per hour and 8 hours per day
([Groq rate limits](https://console.groq.com/docs/rate-limits)). Remove the key with `bolo key` (no argument).

## Updating

- **.deb:** download the new `.deb` and run `sudo apt install ./bolo_<version>_all.deb`. Settings, history and models are kept.
- **pipx:** `pipx install --force --system-site-packages ./bolo_dictation-<version>-py3-none-any.whl`
- **source:** `git pull && ./install.sh`

Then restart Bolo: `bolo quit` (it starts again on the next dictation).

## Uninstalling

| Installed with | Remove the app | Also remove your data |
| --- | --- | --- |
| .deb | `sudo apt remove bolo` | `rm -rf ~/.local/share/bolo ~/.config/bolo` |
| pipx | `pipx uninstall bolo-dictation` | same |
| source | `./uninstall.sh` | `./uninstall.sh --purge` |

To remove the shortcut on GNOME, open Settings → Keyboard → Custom Shortcuts and delete **Bolo**.
To stop Bolo starting at login: `rm ~/.config/autostart/bolo.desktop`.

## Where Bolo keeps things

| Path | What |
| --- | --- |
| `~/.config/bolo/config.json` | settings |
| `~/.config/bolo/groq.key` | your Groq key, if you added one (only you can read it) |
| `~/.local/share/bolo/models/` | speech models |
| `~/.local/share/bolo/bolo.db` | history, dictionary, snippets (SQLite) |
| `~/.local/share/bolo/bolo.log` | log, useful for bug reports |
