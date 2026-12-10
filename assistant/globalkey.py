"""Esc, anywhere, while the floating island is open (KDE Plasma).

The island is a frameless always-on-top tool window that rarely has keyboard focus, so its own Esc handler never hears the key. While it is on
screen NOVA therefore holds Esc as a global shortcut through KGlobalAccel, and lets it go again the moment the island closes, so Esc behaves normally
in every other app the rest of the time. Without KDE (or without the D-Bus service) this quietly does nothing and the island's own Esc handler remains."""
import subprocess

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection

SERVICE, PATH, IFACE = "org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel"
COMPONENT_IFACE = "org.kde.kglobalaccel.Component"
COMPONENT, ACTION = "nova-island", "close"
KEY_ESCAPE = 0x01000000
SET_PRESENT, NO_AUTOLOADING = 0x2, 0x4


class EscapeGrab(QObject):
    pressed = Signal()                       # Esc was pressed while the grab was held

    def __init__(self, parent=None, run=subprocess.run):
        super().__init__(parent)
        self._run, self._held = run, False
        self._action = [COMPONENT, ACTION, "NOVA", "Close the assistant"]

    def _busctl(self, method: str, signature: str, *args: str):
        """busctl marshals the `ai` / `as` arguments exactly; the output is returned, or None when the call failed."""
        try:
            r = self._run(["busctl", "--user", "call", SERVICE, PATH, IFACE, method, signature, *args], capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None

    def _action_args(self) -> list[str]:
        return [str(len(self._action)), *self._action]

    @property
    def held(self) -> bool:
        return self._held

    def grab(self) -> bool:
        """Take Esc. False when KGlobalAccel is missing or another program already owns the key."""
        if self._held:
            return True
        if self._busctl("doRegister", "as", *self._action_args()) is None:
            return False
        flags = str(SET_PRESENT | NO_AUTOLOADING)
        keys = self._busctl("setShortcut", "asaiu", *self._action_args(), "1", str(KEY_ESCAPE), flags)
        if not keys or str(KEY_ESCAPE) not in keys.split():
            self._busctl("unRegister", "as", *self._action_args())
            return False
        QDBusConnection.sessionBus().connect(SERVICE, "/component/" + COMPONENT.replace("-", "_"), COMPONENT_IFACE, "globalShortcutPressed", self, "1on_pressed(QString,QString,qlonglong)")
        self._held = True
        return True

    def release(self) -> None:
        """Give Esc back to every other program."""
        if not self._held:
            return
        self._held = False
        QDBusConnection.sessionBus().disconnect(SERVICE, "/component/" + COMPONENT.replace("-", "_"), COMPONENT_IFACE, "globalShortcutPressed", self, "1on_pressed(QString,QString,qlonglong)")
        self._busctl("setShortcut", "asaiu", *self._action_args(), "0", str(SET_PRESENT | NO_AUTOLOADING))
        self._busctl("unRegister", "as", *self._action_args())

    @Slot(str, str, "qlonglong")
    def on_pressed(self, component: str, action: str, _timestamp: int) -> None:
        if component == COMPONENT and action == ACTION:
            self.pressed.emit()
