#!/bin/bash
# Builds dist/bolo_<version>_all.deb. Needs only dpkg-deb (no root).
#
# Layout: the app in /usr/lib/bolo, `bolo` in /usr/bin, menu entries and icon in /usr/share.
# Python dependencies (faster-whisper, CTranslate2…) are not in Debian/Ubuntu, so the
# install step puts them in a private environment (/usr/lib/bolo/venv) from the
# hash-pinned packaging/requirements.lock. Speech models are downloaded per user on first run.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)"
OUT="dist/bolo_${VERSION}_all.deb"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
R="$STAGE/root"

install -d "$R/usr/lib/bolo" "$R/usr/bin" "$R/usr/share/applications" \
           "$R/usr/share/icons/hicolor/scalable/apps" "$R/usr/share/doc/bolo" "$R/DEBIAN"
cp -r bolo "$R/usr/lib/bolo/"
find "$R/usr/lib/bolo" -name __pycache__ -prune -exec rm -rf {} +
cp packaging/requirements.lock "$R/usr/lib/bolo/requirements.lock"

cat > "$R/usr/bin/bolo" <<'SH'
#!/bin/sh
# Bolo voice typing (installed by the bolo .deb)
if [ ! -x /usr/lib/bolo/venv/bin/python ]; then
  echo "Bolo's Python environment is missing. Reinstall it: sudo apt install --reinstall bolo" >&2
  exit 1
fi
PYTHONPATH=/usr/lib/bolo exec /usr/lib/bolo/venv/bin/python -m bolo "$@"
SH
chmod 755 "$R/usr/bin/bolo"

for f in bolo.desktop bolo-hub.desktop; do
  sed "s|@BIN@|/usr/bin/bolo|g; s|@ICON@|bolo|g" "bolo/assets/$f" > "$R/usr/share/applications/$f"
done
cp bolo/assets/bolo.svg "$R/usr/share/icons/hicolor/scalable/apps/bolo.svg"
cp README.md "$R/usr/share/doc/bolo/README.md"
cp packaging/copyright "$R/usr/share/doc/bolo/copyright"

SIZE="$(du -sk "$R/usr" | cut -f1)"
cat > "$R/DEBIAN/control" <<CTL
Package: bolo
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $((SIZE + 350000))
Depends: python3 (>= 3.10), python3-venv, python3-gi, gir1.2-gtk-3.0, pipewire-bin | alsa-utils, ca-certificates, gir1.2-gstreamer-1.0, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good
Recommends: wl-clipboard, xdotool, gnome-settings-daemon
Suggests: wtype
Maintainer: Swayam <120245434+swayam555@users.noreply.github.com>
Homepage: https://github.com/swayam555/bolo
Description: voice typing for Linux in Hindi, English and Hinglish
 Click the Bolo icon or press Ctrl+Super+Space, speak Hindi, English or a mix,
 and Bolo types it where your cursor is, in English letters (Hinglish).
 .
 Works offline with Whisper models on the CPU. With a free Groq key it can also
 use Whisper large-v3 online for higher accuracy, falling back to offline.
 Speech models (80 MB to 1 GB) are downloaded on first run.
CTL

cat > "$R/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  echo "Bolo: installing its Python libraries (one time, needs internet)..."
  rm -rf /usr/lib/bolo/venv
  python3 -m venv --system-site-packages /usr/lib/bolo/venv
  /usr/lib/bolo/venv/bin/pip install --quiet --no-cache-dir --disable-pip-version-check \
      --require-hashes --only-binary=:all: -r /usr/lib/bolo/requirements.lock
  /usr/lib/bolo/venv/bin/python -m compileall -q /usr/lib/bolo/bolo >/dev/null || true
  command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
  command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
  echo "Bolo installed. Open it from the app menu; it downloads its speech model on first run."
fi
SH
cat > "$R/DEBIAN/prerm" <<'SH'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "upgrade" ]; then
  rm -rf /usr/lib/bolo/venv
  find /usr/lib/bolo -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
fi
SH
chmod 755 "$R/DEBIAN/postinst" "$R/DEBIAN/prerm"

mkdir -p dist
dpkg-deb --root-owner-group -Zxz --build "$R" "$OUT" >/dev/null
echo "$OUT ($(du -h "$OUT" | cut -f1))"
