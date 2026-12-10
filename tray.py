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
    def __init__(self, window, listening=None):
        """listening: optional (always_on: bool, on_toggle: callable(bool), talk: callable()) adds "Talk to Nova" (open the microphone now) and a
        checkable "Always listen for Hey Nova" switch (off: the microphone is only open when asked)."""
        super().__init__(app_icon(), window)
        self.setToolTip("NOVA")
        self._menu = QMenu()
        open_a, quit_a = QAction("Open NOVA", self._menu), QAction("Quit", self._menu)
        open_a.triggered.connect(window.show_window)
        quit_a.triggered.connect(window.quit_app)
        self._menu.addAction(open_a)
        if listening:
            initial, on_toggle, talk = listening
            talk_a = QAction("Talk to Nova", self._menu)
            talk_a.triggered.connect(lambda *_: talk())
            self._menu.addAction(talk_a)
            self._listen_a = QAction('Always listen for "Hey Nova"', self._menu)
            self._listen_a.setCheckable(True)
            self._listen_a.setChecked(initial)
            self._listen_a.toggled.connect(on_toggle)
            self._menu.addAction(self._listen_a)
        self._menu.addAction(quit_a)
        self.setContextMenu(self._menu)
        self.activated.connect(lambda r: r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) and window.show_window())
        self.show()
