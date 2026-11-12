"""How notes look: font, size, spacing, width and which view opens. Stored as one JSON setting and validated
here, so the UI can never save something odd (or a font name that could break out of CSS)."""
import json
import re

KEY = "notes_style"
FONTS = ("sans", "serif", "mono", "rounded", "handwriting")
DEFAULT = {"font": "sans", "custom": "", "size": 15, "lineHeight": 1.7, "width": "normal",
           "align": "left", "view": "split", "paragraphGap": 10}
CHOICES = {"width": ("narrow", "normal", "wide", "full"), "align": ("left", "justify"), "view": ("edit", "split", "preview")}
RANGES = {"size": (11, 32), "lineHeight": (1.2, 2.4), "paragraphGap": (0, 32)}
CUSTOM_FONT = re.compile(r"^[A-Za-z0-9 _-]{0,40}$")


def clean(raw: dict) -> dict:
    """Merge a (possibly partial) style onto the defaults, rejecting anything outside the allowed values."""
    out = dict(DEFAULT)
    for k, v in raw.items():
        if k not in DEFAULT:
            continue
        if k == "font":
            ok = v in FONTS
        elif k == "custom":
            ok = isinstance(v, str) and bool(CUSTOM_FONT.match(v))
        elif k in CHOICES:
            ok = v in CHOICES[k]
        else:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and RANGES[k][0] <= v <= RANGES[k][1]
        if not ok:
            raise ValueError(k)
        out[k] = v
    return out


class NotesStyle:
    def __init__(self, settings):
        self._s = settings

    def get(self) -> dict:
        try:
            return clean(json.loads(self._s.get(KEY) or "{}"))
        except (ValueError, TypeError, AttributeError):
            return dict(DEFAULT)

    def set(self, patch: dict) -> dict:
        merged = {**self.get(), **patch}
        out = clean(merged)
        self._s.set(KEY, json.dumps(out))
        return out
