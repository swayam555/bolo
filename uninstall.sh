#!/bin/bash
# Removes Bolo's launcher, menu entries, shortcut and dock pin.
#   ./uninstall.sh          keep your history/settings and the model
#   ./uninstall.sh --purge  also delete ~/.local/share/bolo and ~/.config/bolo
cd "$(dirname "$(readlink -f "$0")")"
"$HOME/.local/bin/bolo" quit >/dev/null 2>&1 || true
.venv/bin/python -c 'from bolo import hotkey; hotkey.uninstall()' 2>/dev/null || true
favs="$(gsettings get org.gnome.shell favorite-apps 2>/dev/null)"
if [[ "$favs" == *"'bolo.desktop'"* ]]; then
  gsettings set org.gnome.shell favorite-apps "$(python3 -c "import ast,sys; f=ast.literal_eval(sys.argv[1].replace('@as ','')); print([x for x in f if x!='bolo.desktop'])" "$favs")"
fi
rm -f "$HOME/.local/bin/bolo" "$HOME/.local/share/applications/bolo.desktop" \
      "$HOME/.local/share/applications/bolo-hub.desktop" "$HOME/.config/autostart/bolo.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/bolo.svg"
if [[ "${1:-}" == "--purge" ]]; then
  rm -rf "$HOME/.local/share/bolo" "$HOME/.config/bolo"
fi
echo "Bolo removed."
