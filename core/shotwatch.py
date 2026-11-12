"""Hides the floating pill while a screenshot tool starts up.

KWin's per-window "exclude from capture" (core/kwin.py) covers screen sharing and recording, but Spectacle's
screenshots still include such windows. Spectacle claims its D-Bus name before it grabs the screen, so watching
for that name lets the pill disappear first. Nothing is read from the other program; only the bus name is seen."""
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection

SERVICE = "org.freedesktop.DBus"
TOOLS = ("org.kde.Spectacle", "org.flameshot.Flameshot", "org.gnome.Screenshot")


class ShotWatch(QObject):
    started = Signal(str)   # a screenshot tool just appeared on the session bus (its bus name)

    def __init__(self, names=TOOLS, bus=None, parent=None):
        super().__init__(parent)
        self._names = tuple(names)
        self._bus = bus or QDBusConnection.sessionBus()
        self.active = self._bus.isConnected() and self._bus.connect(
            SERVICE, "/org/freedesktop/DBus", SERVICE, "NameOwnerChanged", self, "1_changed(QString,QString,QString)")

    @Slot(str, str, str)
    def _changed(self, name, old, new):
        if name in self._names and new and not old:
            self.started.emit(name)
