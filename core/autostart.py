"""Writes/removes ~/.config/autostart/nova.desktop (start in tray on login)."""
import os
from pathlib import Path


def autostart_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "autostart" / "nova.desktop"


def _quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`") + '"'


def is_enabled() -> bool:
    return autostart_file().is_file()


def set_enabled(enabled: bool, launcher: str) -> None:
    f = autostart_file()
    if not enabled:
        f.unlink(missing_ok=True)  # only ever removes NOVA's own entry
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        "[Desktop Entry]\nType=Application\nName=NOVA\nComment=Local-first personal command center\n"
        f"Exec={_quote(launcher)} --tray\nIcon=nova\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
    )
