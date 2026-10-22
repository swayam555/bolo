#!/bin/bash
# Installs dist/bolo_*.deb on a FRESH Ubuntu (official ubuntu-base image) and checks it works:
# apt resolves the dependencies, the private Python environment installs from the hash-pinned
# lock, `bolo setup --lite` downloads and verifies the speech model, and a recorded clip is
# transcribed. No root and no Docker: a user namespace (unshare --map-auto) + chroot.
#   tests/package/clean_install.sh 24.04 | 22.04
set -euo pipefail
REL="${1:-24.04}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
DEB="$(ls -t "$HERE"/dist/bolo_*_all.deb | head -1)"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/bolo-clean-install"
mkdir -p "$CACHE"
BASE="https://cdimage.ubuntu.com/ubuntu-base/releases/$REL/release"
TAR="$(curl -s --retry 6 --retry-all-errors --retry-delay 5 "$BASE/SHA256SUMS" | grep -oE "ubuntu-base-$REL[.0-9]*-base-amd64\.tar\.gz" | sort -V | tail -1)"
SUM="$(curl -s --retry 6 --retry-all-errors --retry-delay 5 "$BASE/SHA256SUMS" | grep " \*$TAR" | cut -d' ' -f1)"
[ -f "$CACHE/$TAR" ] || curl -sL --retry 6 --retry-all-errors --retry-delay 5 "$BASE/$TAR" -o "$CACHE/$TAR"
echo "$SUM  $CACHE/$TAR" | sha256sum -c --quiet
ROOT="$(mktemp -d "$CACHE/root-$REL.XXXX")"
cleanup() { unshare --map-auto --map-root-user rm -rf "$ROOT"; }
trap cleanup EXIT
cp "$DEB" "$HERE/tests/fixtures/tum.wav" "$HERE/tests/fixtures/english.wav" "$CACHE/"
unshare --map-auto --map-root-user --mount --fork bash -s "$ROOT" "$CACHE" "$(basename "$DEB")" "$TAR" <<'INNER'
set -euo pipefail
ROOT="$1"; CACHE="$2"; DEB="$3"; TAR="$4"
tar -xzf "$CACHE/$TAR" -C "$ROOT" --exclude='./dev/*' 2>/dev/null || [ -x "$ROOT/bin/bash" ]
cp /etc/resolv.conf "$ROOT/etc/resolv.conf"
mkdir -p "$ROOT/test"
cp "$CACHE/$DEB" "$CACHE/tum.wav" "$CACHE/english.wav" "$ROOT/test/"
for d in dev proc sys; do mount --rbind "/$d" "$ROOT/$d"; done
chroot "$ROOT" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root DEBIAN_FRONTEND=noninteractive \
  bash -s "$DEB" <<'CHROOT'
set -euo pipefail
DEB="$1"
echo "== $(. /etc/os-release; echo $PRETTY_NAME), python $(python3 --version 2>/dev/null || echo none)"
apt-get -qq -o APT::Sandbox::User=root update
echo "== apt install ./$DEB"
apt-get -qq -o APT::Sandbox::User=root install -y --no-install-recommends "/test/$DEB" 2>&1 | grep -vE "^(Selecting|Preparing|Unpacking|Setting up|Processing|debconf)" | tail -5
dpkg -s bolo | grep -E "^(Status|Version)"
echo "== bolo --help"; bolo --help | head -2
echo "== bolo setup --lite"; bolo setup --lite
echo "== bolo transcribe"
for f in tum english; do printf '  %s: ' "$f"; bolo transcribe /test/$f.wav; done
echo "== remove"; apt-get -qq -o APT::Sandbox::User=root remove -y bolo >/dev/null; [ ! -d /usr/lib/bolo/venv ] && echo "  private environment removed"
CHROOT
INNER
echo "CLEAN INSTALL OK ($REL)"
