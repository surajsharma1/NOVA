"""System tray icon: Open / Quit."""
from pathlib import Path

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

ICON = Path(__file__).resolve().parent / "resources" / "icons" / "256.png"   # PNG: the SVG is large and slow to parse at start-up


def app_icon() -> QIcon:
    return QIcon(str(ICON)) if ICON.is_file() else QIcon.fromTheme("applications-system")


def available() -> bool:
    return QSystemTrayIcon.isSystemTrayAvailable()


class Tray(QSystemTrayIcon):
    def __init__(self, window):
        super().__init__(app_icon(), window)
        self.setToolTip("NOVA")
        self._menu = QMenu()
        open_a, quit_a = QAction("Open NOVA", self._menu), QAction("Quit", self._menu)
        open_a.triggered.connect(window.show_window)
        quit_a.triggered.connect(window.quit_app)
        self._menu.addActions([open_a, quit_a])
        self.setContextMenu(self._menu)
        self.activated.connect(lambda r: r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) and window.show_window())
        self.show()
