"""The lasso: a glowing ring drawn round whatever Nova is pointing at ("where is the Save button?"), on top of everything.

It is a transparent window that covers the screen, lets every click through and never takes the keyboard focus, so it can sit above any app without
getting in the way. The ring pulses for a couple of seconds and then fades away by itself. Positions arrive as fractions of the screen (see
assistant.screen.Mark), so they do not depend on the display's scaling."""
import math

from PySide6.QtCore import QRectF, QTimer, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

PAD_PX, MIN_SIZE_PX = 14, 56
DURATION_MS = 2800
FADE_MS = 450
ACCENT = QColor(124, 92, 255)          # NOVA's violet


def ring_rect(mark, width: int, height: int):
    """(x, y, w, h) in pixels of the ring for a Mark on a width x height screen, kept on the screen; None if the numbers make no sense."""
    values = (mark.fx, mark.fy, mark.fw, mark.fh)
    if width <= 0 or height <= 0 or not all(math.isfinite(v) for v in values):
        return None
    w = max(MIN_SIZE_PX, mark.fw * width + 2 * PAD_PX)
    h = max(MIN_SIZE_PX, mark.fh * height + 2 * PAD_PX)
    cx, cy = (mark.fx + mark.fw / 2) * width, (mark.fy + mark.fh / 2) * height
    x = min(max(0, cx - w / 2), max(0, width - w))
    y = min(max(0, cy - h / 2), max(0, height - h))
    return x, y, min(w, width), min(h, height)


class LassoOverlay(QWidget):
    mark_requested = Signal(object)        # a Mark: safe to emit from any thread (the voice thread does)

    def __init__(self, duration_ms: int = DURATION_MS):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._rect, self._phase, self._opacity, self._duration = None, 0.0, 1.0, duration_ms
        self._pulse = QVariantAnimation(self)
        self._pulse.setStartValue(0.0)
        self._pulse.setEndValue(1.0)
        self._pulse.setDuration(900)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(self._on_phase)
        self._fade = QVariantAnimation(self)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.setDuration(FADE_MS)
        self._fade.valueChanged.connect(self._on_fade)
        self._fade.finished.connect(self._finish)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade.start)
        self.mark_requested.connect(self.show_mark)

    def show_mark(self, mark) -> None:
        if len(QGuiApplication.screens()) > 1:        # the screenshot spans every monitor: the ring would land on the wrong one, so show none
            return
        screen = QGuiApplication.primaryScreen()
        if screen is not None and not self.isVisible():
            self.setGeometry(screen.geometry())
        if self._rect is None and not self.isVisible():
            self._rect = (0, 0, 1, 1)
        rect = ring_rect(mark, self.width(), self.height())
        if rect is None:
            return
        self._rect = rect
        self._fade.stop()
        self._opacity = 1.0
        if not self.isVisible():
            # Wayland lets a client choose its size but not its position: a normal window is moved to fit under the panels, which put the ring
            # tens of pixels away from its target. A full-screen window is always exactly the screen.
            self.showFullScreen()
        self.raise_()
        self._pulse.start()
        self._timer.start(self._duration)
        self.update()

    def _on_phase(self, value) -> None:
        self._phase = float(value)
        self.update()

    def _on_fade(self, value) -> None:
        self._opacity = float(value)
        self.update()

    def _finish(self) -> None:
        self._pulse.stop()
        self._timer.stop()
        self._rect = None
        self.hide()

    def paintEvent(self, _event) -> None:
        if self._rect is None:
            return
        x, y, w, h = self._rect
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._opacity)
        grow = 6 * math.sin(self._phase * math.pi)                       # the ring breathes
        box = QRectF(x - grow, y - grow, w + 2 * grow, h + 2 * grow)
        glow = QRadialGradient(box.center(), max(box.width(), box.height()) * 0.75)
        glow.setColorAt(0.55, QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 0))
        glow.setColorAt(0.8, QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 70))
        glow.setColorAt(1.0, QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(box.adjusted(-18, -18, 18, 18))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 235), 6))                    # white under-stroke so the ring shows on dark and light apps alike
        p.drawEllipse(box)
        p.setPen(QPen(ACCENT, 3.5))
        p.drawEllipse(box)
        p.end()
