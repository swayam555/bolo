#!/bin/bash
# Bolo installer: no sudo needed (unless system packages are missing).
#   ./install.sh            install everything, set the shortcut, pin to the dock
#   ./install.sh --no-pin   don't add the icon to the dock
#   ./install.sh --lite     small download (~80 MB); best with a free Groq key (bolo key gsk_…)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
HERE="$PWD"
BIN="$HOME/.local/bin/bolo"
MODELS="$HOME/.local/share/bolo/models"
PIN=1
LITE=
for a in "$@"; do
  case "$a" in
    --no-pin) PIN=0 ;;
    --lite) LITE=1 ;;   # Hinglish model only (~80 MB): pair it with a free Groq key
  esac
done

say() { printf '\033[1;31m●\033[0m %s\n' "$*"; }

# Undo snap-terminal environment overrides that crash GTK (VS Code snap etc.)
for v in $(env | grep -oE '^[A-Z_]+_VSCODE_SNAP_ORIG' || true); do
  o=${v%_VSCODE_SNAP_ORIG}; val="${!v}"; if [ -z "$val" ]; then unset "$o"; else export "$o=$val"; fi; unset "$v"
done
[[ "${GSETTINGS_SCHEMA_DIR:-}" == */snap/* ]] && unset GSETTINGS_SCHEMA_DIR GTK_EXE_PREFIX GTK_PATH GIO_MODULE_DIR GTK_IM_MODULE_FILE LOCPATH

say "Checking system packages"
missing=()
python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null || missing+=(python3-gi gir1.2-gtk-3.0)
command -v pw-record >/dev/null || missing+=(pipewire-bin)
command -v wl-copy >/dev/null || missing+=(wl-clipboard)
# read aloud: GStreamer (preinstalled on Ubuntu desktops) with scaletempo for speed changes
python3 -c 'import gi; gi.require_version("Gst","1.0"); from gi.repository import Gst; Gst.init(None); assert Gst.ElementFactory.find("scaletempo") and Gst.ElementFactory.find("appsrc")' 2>/dev/null \
  || missing+=(gir1.2-gstreamer-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good)
if ((${#missing[@]})); then
  echo "Please run:  sudo apt install ${missing[*]}"
  exit 1
fi

if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  say "Installing uv (Python package manager, user-local)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"

say "Creating the Python environment"
[ -x .venv/bin/python ] || "$UV" venv --python /usr/bin/python3 --system-site-packages .venv
"$UV" pip install -q --python .venv/bin/python --require-hashes -r packaging/requirements.lock

say "Downloading the speech models (verified; skipped if already there)"
.venv/bin/python -m bolo setup ${LITE:+--lite}

say "Installing the launcher, icon and menu entries"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.config/autostart" \
         "$HOME/.local/share/icons/hicolor/scalable/apps"
chmod +x bin/bolo
ln -sf "$HERE/bin/bolo" "$BIN"
ICON="$HOME/.local/share/icons/hicolor/scalable/apps/bolo.svg"
cp bolo/assets/bolo.svg "$ICON"
for f in bolo.desktop bolo-hub.desktop; do
  sed "s|@BIN@|$BIN|g; s|@ICON@|$ICON|g" "bolo/assets/$f" > "$HOME/.local/share/applications/$f"
done
sed "s|@BIN@|$BIN|g; s|@ICON@|$ICON|g" bolo/assets/bolo-autostart.desktop > "$HOME/.config/autostart/bolo.desktop"
update-desktop-database -q "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true

if command -v gsettings >/dev/null && gsettings list-schemas | grep -q org.gnome.settings-daemon.plugins.media-keys; then
  say "Setting the keyboard shortcut"
  "$BIN" hotkey || echo "  (pick another one later in Bolo Settings → Settings)"
  "$BIN" hotkey read || echo "  (read-aloud shortcut: pick one later in Bolo → Read aloud)"
  if ((PIN)) && gsettings list-schemas | grep -q '^org.gnome.shell$'; then
    favs="$(gsettings get org.gnome.shell favorite-apps)"
    if [[ "$favs" != *"'bolo.desktop'"* ]]; then
      gsettings set org.gnome.shell favorite-apps "$(python3 -c "import ast,sys; f=ast.literal_eval(sys.argv[1].replace('@as ','')); print(f+['bolo.desktop'])" "$favs")"
      say "Pinned Bolo to the dock"
    fi
  fi
fi

say "Starting Bolo in the background"
"$BIN" ping >/dev/null && echo "  ready"

cat <<EOF

Done. To dictate:
  • click the Bolo icon in the dock (or press $(.venv/bin/python -c 'from bolo import hotkey; from bolo.config import Config; print(hotkey.pretty(Config()["hotkey"]))')),
  • speak Hindi or English, watch the pop-up,
  • click the icon again, press the shortcut again, or click ✓. The text is typed where your cursor is.
Settings, history, dictionary, snippets: open "Bolo Settings" or run  bolo hub
EOF
