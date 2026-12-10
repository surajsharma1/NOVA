"""Run in its own process by test_lasso.py (Qt wants its own QApplication). Prints one JSON line: {check: True | reason}."""
import json
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from assistant.lasso import LassoOverlay
from assistant.screen import Mark

app = QApplication([])
res = {}

o = LassoOverlay()
flags = o.windowFlags()
res["lets_clicks_through"] = bool(flags & Qt.WindowType.WindowTransparentForInput) or "not transparent for input"
res["stays_on_top"] = bool(flags & Qt.WindowType.WindowStaysOnTopHint) or "not on top"
res["never_activates"] = o.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating) or "would take focus"

o = LassoOverlay(duration_ms=50)
o.resize(400, 300)
o.show_mark(Mark(0.4, 0.4, 0.2, 0.2))
res["shows"] = o.isVisible() or "not visible after show_mark"
img = o.grab().toImage()
drawn = sum(1 for x in range(0, 400, 4) for y in range(0, 300, 4) if img.pixelColor(x, y).alpha() > 0)
res["paints_a_ring"] = drawn > 10 or f"only {drawn} sampled pixels drawn"
centre = img.pixelColor(200, 150).alpha()
res["ring_is_hollow"] = centre < 80 or f"centre pixel alpha {centre}: the control would be covered"
o._finish()
res["hides_itself"] = (not o.isVisible()) or "still visible after finishing"

o.show_mark(Mark(float("nan"), 0, 0.1, 0.1))
res["ignores_nonsense"] = (not o.isVisible()) or "a nonsense mark was shown"
print(json.dumps(res))
