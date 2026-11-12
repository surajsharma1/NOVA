"""User-uploaded background pictures. Files live in the private data folder (0700/0600); the web window only ever
receives them as data URLs through the bridge, so no file path is exposed and nothing is fetched from anywhere."""
import base64
import binascii
import json
import os
import uuid
from pathlib import Path

from core.bridge import ApiError

MAX_BYTES = 6_000_000        # per picture, after decoding
MAX_THUMB = 200_000
MAX_ITEMS = 24
KEY_ITEMS, KEY_CURRENT = "bg_items", "bg_current"
# Animated backgrounds: NOVA's own water (nova-water) + ThreeUI Community ones. Keep in sync with web/components/threeui/bg/registry.tsx (a test checks).
ANIMATED = ("nova-water", "bell-field", "liquid-form", "ribbon-field", "stream-convergence", "condensation", "energy-orb", "crt-terminal",
            "generative-tree", "flow-field")
ANIM_PREFIX = "anim:"
PREF_RANGES = {"dim": (0, 90), "blur": (0, 24)}
DEFAULT_PREFS = {"dim": 45, "blur": 0}


def sniff(b: bytes) -> str:
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    return ""


MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def _decode(data, limit: int, what: str) -> bytes:
    if not isinstance(data, str):
        raise ApiError(f"The {what} is missing.")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(f"The {what} couldn't be read.")
    if not raw or len(raw) > limit:
        raise ApiError(f"The {what} is too large." if raw else f"The {what} is empty.")
    return raw


class Backgrounds:
    def __init__(self, settings, folder: Path):
        self._s, self._dir = settings, Path(folder)

    def _items(self) -> list:
        try:
            v = json.loads(self._s.get(KEY_ITEMS) or "[]")
            return [i for i in v if isinstance(i, dict) and i.get("id") and i.get("ext") in MIME]
        except (ValueError, TypeError):
            return []

    def _save(self, items: list) -> None:
        self._s.set(KEY_ITEMS, json.dumps(items))

    def _path(self, item: dict, thumb=False) -> Path:
        return self._dir / (f"{item['id']}.thumb.jpg" if thumb else f"{item['id']}.{item['ext']}")

    def _data_url(self, path: Path, mime: str) -> str:
        try:
            return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
        except OSError:
            return ""

    def add(self, name, data, thumb) -> dict:
        items = self._items()
        if len(items) >= MAX_ITEMS:
            raise ApiError(f"You can keep up to {MAX_ITEMS} backgrounds. Delete one first.")
        raw, small = _decode(data, MAX_BYTES, "picture"), _decode(thumb, MAX_THUMB, "preview")
        ext = sniff(raw)
        if not ext or sniff(small) != "jpg":
            raise ApiError("Please choose a PNG, JPEG or WebP picture.")
        name = " ".join(str(name or "").split())[:60] or "Background"
        item = {"id": uuid.uuid4().hex, "name": name, "ext": ext}
        self._dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self._dir, 0o700)
        for path, blob in ((self._path(item), raw), (self._path(item, True), small)):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(blob)
        self._save(items + [item])
        self._s.set(KEY_CURRENT, item["id"])          # a picture you just added is the one you want to see
        return {"id": item["id"]}

    def animated(self) -> list:
        return list(ANIMATED)

    def list(self) -> list:
        return [{"id": i["id"], "name": i["name"], "thumb": self._data_url(self._path(i, True), "image/jpeg"),
                 "current": i["id"] == self._s.get(KEY_CURRENT)} for i in self._items()]

    def _find(self, bg_id) -> dict:
        for i in self._items():
            if i["id"] == bg_id:
                return i
        raise ApiError("That background no longer exists.")

    def get(self, bg_id) -> dict:
        i = self._find(bg_id)
        return {"id": i["id"], "dataUrl": self._data_url(self._path(i), MIME[i["ext"]])}

    def select(self, bg_id) -> None:
        if bg_id and bg_id.startswith(ANIM_PREFIX):
            if bg_id[len(ANIM_PREFIX):] not in ANIMATED:
                raise ApiError("That animated background doesn't exist.")
        elif bg_id:
            self._find(bg_id)
        self._s.set(KEY_CURRENT, bg_id or "")

    def delete(self, bg_id) -> None:
        i = self._find(bg_id)
        for p in (self._path(i), self._path(i, True)):
            p.unlink(missing_ok=True)
        self._save([x for x in self._items() if x["id"] != bg_id])
        if self._s.get(KEY_CURRENT) == bg_id:
            self._s.set(KEY_CURRENT, "")

    def prefs(self, patch=None) -> dict:
        try:
            cur = {**DEFAULT_PREFS, **json.loads(self._s.get("bg_prefs") or "{}")}
        except (ValueError, TypeError):
            cur = dict(DEFAULT_PREFS)
        for k, v in (patch or {}).items():
            lo, hi = PREF_RANGES.get(k, (None, None))
            if lo is None or isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise ApiError(f"That value isn't allowed for “{k}”.")
            cur[k] = v
        if patch:
            self._s.set("bg_prefs", json.dumps(cur))
        return cur

    def current(self) -> dict:
        bg_id = self._s.get(KEY_CURRENT)
        out = {"id": "", "dataUrl": "", "animated": "", **self.prefs()}
        if bg_id.startswith(ANIM_PREFIX):
            anim = bg_id[len(ANIM_PREFIX):]
            out["animated"] = anim if anim in ANIMATED else ""
            return out
        try:
            out.update(self.get(bg_id)) if bg_id else None
        except ApiError:
            self._s.set(KEY_CURRENT, "")
        return out
