"""The desktop's own colours (the KDE colour scheme) as the CSS tokens the UI uses, so NOVA looks like it belongs on the desktop it runs on.
The UI is designed for dark surfaces: from a light scheme only the accent is taken."""
from __future__ import annotations

DARK_LUMINANCE = 0.45


def _hex(c) -> str:
    return f"#{c.red():02x}{c.green():02x}{c.blue():02x}"


def _luminance(c) -> float:
    return (0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()) / 255


def tokens(palette) -> dict:
    """{"accent", and, for a dark scheme, "bg", "surface", "raised", "line", "ink", "muted"}: hex colours. `palette` is a QPalette."""
    from PySide6.QtGui import QPalette
    role = QPalette.ColorRole
    out = {"accent": _hex(palette.color(role.Highlight))}
    window, text = palette.color(role.Window), palette.color(role.WindowText)
    if _luminance(window) <= DARK_LUMINANCE and _luminance(text) > 0.6:
        out.update(bg=_hex(window), surface=_hex(palette.color(role.Base)), raised=_hex(palette.color(role.Button)),
                   line=_hex(palette.color(role.Mid)), ink=_hex(text), muted=_hex(palette.color(role.PlaceholderText)))
    return out


def current() -> dict:
    try:
        from PySide6.QtGui import QGuiApplication
        return tokens(QGuiApplication.palette())
    except Exception:                                          # noqa: BLE001 — no desktop palette (tests, headless): the UI keeps its own colours
        return {}
