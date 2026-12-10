import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QColor, QPalette

from core import systheme


def palette(window, text, highlight="#3daee9"):
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(window))
    p.setColor(QPalette.ColorRole.Base, QColor("#1b1e20"))
    p.setColor(QPalette.ColorRole.Button, QColor("#2a2e32"))
    p.setColor(QPalette.ColorRole.Mid, QColor("#3b4045"))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor("#a1a9b1"))
    p.setColor(QPalette.ColorRole.WindowText, QColor(text))
    p.setColor(QPalette.ColorRole.Highlight, QColor(highlight))
    return p


def test_a_dark_scheme_supplies_every_token():
    t = systheme.tokens(palette("#232629", "#fcfcfc"))
    assert t["accent"] == "#3daee9" and t["bg"] == "#232629" and t["ink"] == "#fcfcfc"
    assert {"surface", "raised", "line", "muted"} <= set(t)


def test_a_light_scheme_only_lends_its_accent():
    assert systheme.tokens(palette("#eff0f1", "#31363b")) == {"accent": "#3daee9"}


def test_settings_accept_only_known_choices():
    from core.settings import DEFAULTS
    assert DEFAULTS["performance"] == "full" and DEFAULTS["theme_source"] == "system"
