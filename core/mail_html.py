"""Turns the HTML of an e-mail into markup that is safe to show inside a sandboxed frame.

An allow-list rebuild, not a blacklist: only known layout tags and attributes survive, scripts / frames / forms / event handlers are gone, links can only be
http(s) or mailto and never navigate (the UI opens them in the user's real browser), and remote images, tracking pixels and CSS url() are blocked unless the
caller asks for images. Pure logic with no I/O."""
import html
import re
from html.parser import HTMLParser

SAFE_TAGS = frozenset(
    "a abbr address article aside b bdi bdo big blockquote br caption center cite code col colgroup dd del details dfn div dl dt em figcaption figure "
    "font footer h1 h2 h3 h4 h5 h6 header hr i img ins kbd li main mark nav ol p pre q s samp section small span strike strong sub summary sup table "
    "tbody td tfoot th thead tr tt u ul var wbr".split())
VOID = frozenset({"br", "hr", "img", "col", "wbr"})
DROP_WITH_CONTENT = frozenset({"script", "iframe", "frame", "frameset", "object", "embed", "applet", "svg", "math", "template", "noscript", "title",
                               "video", "audio", "canvas", "select", "option", "textarea", "button", "datalist", "dialog", "xml"})
PLAIN_ATTRS = frozenset("align valign width height bgcolor color border cellpadding cellspacing colspan rowspan dir lang title alt face size nowrap".split())
LINK_SCHEMES = ("http:", "https:", "mailto:")
IMAGE_SCHEMES = ("http:", "https:")
DATA_IMAGE = re.compile(r"data:image/(png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=\s]+\Z", re.I)
MAX_HTML = 2_000_000
MAX_URL = 4000
_CSS_BAD = re.compile(r"@import[^;]*;?|url\s*\([^)]*\)|expression\s*\([^)]*\)|behaviou?r\s*:[^;]*|-moz-binding\s*:[^;]*|javascript:[^;]*", re.I)
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_CTRL = re.compile(r"[\x00-\x20\x7f-\x9f​-‏ -‮﻿]")

PAGE = ('<!doctype html><html><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src {img}; style-src \'unsafe-inline\'">'
        '<style>html{{color-scheme:light}}body{{margin:0;padding:12px;background:#fff;color:#1a1a1a;font:14px/1.5 system-ui,sans-serif;'
        'overflow-wrap:anywhere}}img{{max-width:100%;height:auto}}table{{max-width:100%}}a{{color:#1a56db;cursor:pointer}}'
        'blockquote{{margin:8px 0 8px 4px;padding-left:12px;border-left:3px solid #ccc;color:#555}}</style></head><body>{body}</body></html>')


def clean_css(css: str) -> str:
    """CSS with everything that can fetch, execute or bind removed (url(), @import, expression(), behavior, -moz-binding)."""
    css = _CSS_COMMENT.sub("", css)
    for _ in range(3):                                # a removal can splice a new bad token together: repeat until stable
        new = _CSS_BAD.sub("", css)
        if new == css:
            break
        css = new
    return css.replace("<", "").replace("\\", "")


def _norm_url(value: str) -> str:
    return _CTRL.sub("", value or "")


def safe_link(value: str) -> str:
    """The URL if it is http(s) or mailto, else an empty string."""
    url = _norm_url(value)
    return url if url.lower().startswith(LINK_SCHEMES) and len(url) <= MAX_URL else ""


class _Cleaner(HTMLParser):
    def __init__(self, allow_images: bool, cids: dict):
        super().__init__(convert_charrefs=True)
        self.out, self._skip, self._in_style = [], 0, False
        self.allow_images, self.cids = allow_images, cids
        self.blocked = 0                              # remote images (and CSS urls) that were held back

    # ---- tags
    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT:
            self._skip += 1
            return
        if self._skip:
            return
        if tag == "style":
            self._in_style = True
            self.out.append("<style>")
        elif tag in SAFE_TAGS:
            self._emit(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT or self._skip:
            return
        if tag in SAFE_TAGS:
            self._emit(tag, attrs)

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            self._skip = max(0, self._skip - 1)
        elif self._skip:
            return
        elif tag == "style":
            self._in_style = False
            self.out.append("</style>")
        elif tag in SAFE_TAGS and tag not in VOID:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self._skip:
            return
        self.out.append(clean_css(data) if self._in_style else html.escape(data, quote=False))

    def _emit(self, tag: str, attrs: list) -> None:
        kept = self._attrs(tag, dict((k, v or "") for k, v in attrs))
        if tag == "img" and not kept.get("src"):
            self.out.append(f'<span class="blocked-image">{html.escape(kept.get("alt", ""))}</span>' if kept.get("alt") else "")
            return
        text = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in kept.items())
        self.out.append(f"<{tag}{text}>")

    # ---- attributes
    def _attrs(self, tag: str, attrs: dict) -> dict:
        kept = {k: v for k, v in attrs.items() if k in PLAIN_ATTRS and len(v) < 500}
        if attrs.get("style"):
            style = clean_css(attrs["style"])
            if style.strip():
                kept["style"] = style
        if tag == "a":
            link = safe_link(attrs.get("href", ""))
            kept["href"] = "#"                        # a click must never navigate the frame: the UI reads data-href and opens the real browser
            if link:
                kept["data-href"] = link
            kept["rel"] = "noopener noreferrer"
        if tag == "img":
            src = self._image(attrs)
            kept.pop("src", None)
            if src:
                kept["src"] = src
                kept["referrerpolicy"] = "no-referrer"
        return kept

    def _image(self, attrs: dict) -> str:
        src = _norm_url(attrs.get("src", ""))
        low = src.lower()
        if _tiny(attrs):
            return ""                                 # 1x1 tracking pixel: never shown, even with images on
        if low.startswith("cid:"):
            return self.cids.get(src[4:].strip("<>"), "")
        if low.startswith("data:"):
            return src if DATA_IMAGE.match(src) else ""
        if low.startswith(IMAGE_SCHEMES) and len(src) <= MAX_URL:
            if self.allow_images:
                return src
            self.blocked += 1
        return ""


def _tiny(attrs: dict) -> bool:
    def px(v):
        m = re.match(r"\s*(\d+)\s*(px)?\s*\Z", v or "")
        return int(m.group(1)) if m else None
    w, h = px(attrs.get("width")), px(attrs.get("height"))
    return (w is not None and w <= 1) or (h is not None and h <= 1)


def sanitize(markup: str, allow_images: bool = False, cids: dict | None = None) -> dict:
    """{'html': a complete document for a sandboxed iframe's srcdoc, 'blockedImages': how many remote images were held back}.

    With allow_images=False nothing in the result can touch the network. `cids` maps Content-IDs to data: URIs of inline images."""
    cleaner = _Cleaner(allow_images, cids or {})
    try:
        cleaner.feed((markup or "")[:MAX_HTML])
        cleaner.close()
    except Exception:  # noqa: BLE001 - a malformed message must degrade to what was parsed so far, never to an error screen
        pass
    img = "data: https: http:" if allow_images else "data:"
    return {"html": PAGE.format(img=img, body="".join(cleaner.out)), "blockedImages": cleaner.blocked}
