#!/usr/bin/env bash
# Registers the global keyboard shortcuts that wake Nova without saying "Hey Nova" (KDE Plasma):
#   Meta+Space and Ctrl+Alt+Space  ->  tools/wake.py   (opens the Nova window and listens for one command; starts NOVA if it is not running)
# Run by hand. `--remove` takes the shortcuts and the launcher entry away again.
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
apps="$data/applications"
entry="$apps/nova-wake.desktop"
ID_COMPONENT="nova-wake.desktop"
# Qt key codes: Meta+Space = 0x10000020, Ctrl+Alt+Space = 0x0C000020
KEYS=(268435488 201326624)

accel() { busctl --user call org.kde.kglobalaccel /kglobalaccel org.kde.KGlobalAccel "$@"; }

if [ "${1:-}" = "--remove" ]; then
    accel unregister ss "$ID_COMPONENT" "_launch" >/dev/null 2>&1 || true
    rm -f "$entry"
    command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
    echo "[nova] wake shortcuts removed"; exit 0
fi

command -v busctl >/dev/null || { echo "[nova] busctl not found: set the shortcut by hand in System Settings > Keyboard > Shortcuts, command: \"$here/start.sh\" --wake"; exit 1; }
mkdir -p "$apps"
cat > "$entry" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Talk to Nova
Comment=Wake Nova without saying "Hey Nova"
Exec=python3 "$here/tools/wake.py"
Icon=nova
Terminal=false
NoDisplay=true
StartupNotify=false
DESKTOP
command -v update-desktop-database >/dev/null && update-desktop-database "$apps" 2>/dev/null || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true

action=("$ID_COMPONENT" "_launch" "Talk to Nova" "Talk to Nova")
accel doRegister as 4 "${action[@]}" >/dev/null
accel setShortcut asaiu 4 "${action[@]}" "${#KEYS[@]}" "${KEYS[@]}" 2 >/dev/null
echo "[nova] shortcuts set: Meta+Space and Ctrl+Alt+Space  ->  Nova listens (no \"Hey Nova\" needed). Remove with: $0 --remove"
