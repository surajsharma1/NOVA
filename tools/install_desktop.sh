#!/usr/bin/env bash
# Registers NOVA with the desktop for the current user: launcher entry + icon (dock, taskbar, app menu, tray).
# Run by hand (start.sh no longer does it). `--remove` uninstalls.
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
icons="$data/icons/hicolor"
apps="$data/applications"
changed=0
if [ "${1:-}" = "--remove" ]; then
    rm -f "$apps/nova.desktop" "$icons"/*/apps/nova.png "$icons/scalable/apps/nova.svg"
    command -v update-desktop-database >/dev/null && update-desktop-database "$apps" 2>/dev/null || true
    command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
    echo "[nova] removed launcher and icons"; exit 0
fi
mkdir -p "$apps" "$icons/scalable/apps"
for f in "$here"/resources/icons/*.png; do
    n="$(basename "$f" .png)"
    mkdir -p "$icons/${n}x${n}/apps"
    cmp -s "$f" "$icons/${n}x${n}/apps/nova.png" 2>/dev/null || { cp "$f" "$icons/${n}x${n}/apps/nova.png"; changed=1; }
done
# No scalable SVG: the rose SVG is huge and KDE's renderer draws it on a black square. The brightened PNGs are used instead.
[ -e "$icons/scalable/apps/nova.svg" ] && { rm -f "$icons/scalable/apps/nova.svg"; changed=1; }

entry="$apps/nova.desktop"
want="[Desktop Entry]
Type=Application
Name=NOVA
Comment=Local-first personal command center
Exec=\"$here/start.sh\" %U
Icon=nova
Terminal=false
Categories=Utility;
StartupWMClass=nova
StartupNotify=false"
if [ "$(cat "$entry" 2>/dev/null)" != "$want" ] || [ "$changed" = 1 ]; then
    printf '%s\n' "$want" > "$entry"
    command -v update-desktop-database >/dev/null && update-desktop-database "$apps" 2>/dev/null || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$icons" 2>/dev/null || true
    command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
    echo "[nova] installed launcher and icon"
fi
