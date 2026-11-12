"""Your music folders: finds songs, reads their tags and cover art, and hands the player opaque track ids.
The page never gets file paths. Folders must be inside your home folder or a connected drive (see FolderBrowser), and
the private nova://art/<id> route streams only thumbnails made by this library."""
import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path

from core.bridge import ApiError
from core.fs_browse import SKIP, FolderBrowser

AUDIO_EXT = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".wav", ".m4a", ".aac", ".wma", ".alac", ".aif", ".aiff", ".ape", ".mka", ".weba"}
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".jfif", ".avif", ".heic", ".svg")
COVER_NAMES = ("cover", "folder", "front", "album", "albumart", "albumartsmall", "artwork", "thumb", "thumbnail", "art", "poster")
MAX_TRACKS = 20000
MAX_IMAGE = 12 * 1024 * 1024
THUMB = 360
ROOTS_SETTING = "music_roots"
LEAD_NUMBER = re.compile(r"^\s*\d{1,3}\s*[-._)]\s*")


def tags_from_name(stem: str):
    """(title, artist) guessed from a file name such as '03 - Artist - Title'."""
    name = LEAD_NUMBER.sub("", stem).replace("_", " ").strip() or stem
    artist, sep, title = name.partition(" - ")
    return (title.strip(), artist.strip()) if sep and title.strip() else (name, "")


def read_tags(path: str) -> dict:
    """Title/artist/album/length from the file's own tags; {} if unreadable. Cheap: reads headers only."""
    try:
        import mutagen
        f = mutagen.File(path, easy=True)
    except Exception:       # noqa: BLE001 - any broken file just keeps its file-name based tags
        return {}
    if f is None:
        return {}
    first = lambda k: str((f.tags.get(k) or [""])[0]).strip() if f.tags else ""   # noqa: E731
    return {"title": first("title"), "artist": first("artist") or first("albumartist"), "album": first("album"),
            "length": float(getattr(f.info, "length", 0) or 0)}


def _picture_from_tags(f) -> "bytes | None":
    pics = getattr(f, "pictures", None)           # FLAC / Ogg FLAC
    if pics:
        return bytes(pics[0].data)
    tags = getattr(f, "tags", f)
    if tags is None:
        return None
    if hasattr(tags, "getall"):                   # ID3 (mp3, wav, aiff)
        apic = tags.getall("APIC")
        if apic:
            return bytes(next((a for a in apic if a.type == 3), apic[0]).data)
    if hasattr(tags, "__contains__") and "covr" in tags:     # MP4 / m4a
        return bytes(tags["covr"][0])
    for key in ("metadata_block_picture", "METADATA_BLOCK_PICTURE"):   # Ogg Vorbis / Opus
        if key in tags:
            import base64
            from mutagen.flac import Picture
            return bytes(Picture(base64.b64decode(tags[key][0])).data)
    if "WM/Picture" in tags:                      # WMA
        return bytes(tags["WM/Picture"][0].value)
    return None


def embedded_picture(path: str):
    """Raw bytes of the cover picture stored inside the audio file (any tag format), or None."""
    try:
        import mutagen
        f = mutagen.File(path)
        got = _picture_from_tags(f) if f is not None else None
        if got:
            return got
    except Exception:       # noqa: BLE001 - fall through to reading the ID3 tag directly
        pass
    try:
        from mutagen.id3 import ID3          # files whose audio frames mutagen can't parse can still carry an ID3 cover
        return _picture_from_tags(ID3(path))
    except Exception:       # noqa: BLE001
        return None


def folder_picture(folder: str):
    """Path of a cover image sitting next to the songs (cover.jpg, folder.png, any image if there is only one...), or None."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    imgs = [n for n in names if n.lower().endswith(IMAGE_EXT) and not n.startswith(".")]
    if not imgs:
        return None
    for want in COVER_NAMES:
        hit = next((n for n in imgs if os.path.splitext(n)[0].lower() == want), None)
        if hit:
            return os.path.join(folder, hit)
    hit = next((n for n in imgs if any(w in n.lower() for w in COVER_NAMES)), None)
    return os.path.join(folder, hit or imgs[0]) if hit or len(imgs) == 1 else None


def to_thumbnail(data: bytes, size: int = THUMB):
    """JPEG bytes of the picture scaled to fit `size` (any format Qt can read: jpg, png, webp, bmp, gif, tiff, svg...), or None."""
    if not data or len(data) > MAX_IMAGE:
        return None
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage
    img = QImage()
    if not img.loadFromData(data):
        if data.lstrip()[:5] in (b"<?xml", b"<svg "):
            from PySide6.QtCore import QByteArray as _B
            from PySide6.QtGui import QPainter
            from PySide6.QtSvg import QSvgRenderer
            r = QSvgRenderer(_B(data))
            if not r.isValid():
                return None
            img = QImage(size, size, QImage.Format.Format_RGB32)
            img.fill(0x1A1D24)
            p = QPainter(img)
            r.render(p)
            p.end()
        else:
            return None
    if img.isNull():
        return None
    if img.width() > size or img.height() > size:
        img = img.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_RGB32)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPEG", 85)
    return bytes(QByteArray(buf.data()))


class MusicLibrary:
    def __init__(self, settings, folders: FolderBrowser = None, index_path=None, thumb=to_thumbnail, tags=read_tags, picture=embedded_picture):
        self._settings, self._folders = settings, folders or FolderBrowser()
        self._index_path, self._thumb, self._tags, self._picture = index_path, thumb, tags, picture
        self._lock = threading.RLock()
        self._tracks = []           # ordered list of dicts (public fields + "path")
        self._by_id = {}
        self._roots_real = []
        self._meta = self._load_index()
        self._art = OrderedDict()   # track id -> jpeg bytes or None (None = looked, nothing found)
        self._gen = 0               # bumped by every rescan so an old indexing thread stops
        self.indexed, self.scanning = 0, False
        self._error = ""

    # ---- roots (the folders that are always searched)
    def roots(self) -> list:
        raw = self._settings.get(ROOTS_SETTING)
        try:
            saved = json.loads(raw) if raw else None
        except ValueError:
            saved = None
        if saved is None:                       # never configured: use the usual music folder if there is one
            m = Path.home() / "Music"
            saved = [str(m)] if m.is_dir() else []
        return [r for r in saved if isinstance(r, str)]

    def _save_roots(self, roots) -> None:
        self._settings.set(ROOTS_SETTING, json.dumps(roots))

    def add_root(self, path) -> dict:
        if not isinstance(path, str) or not path.strip():
            raise ApiError("Choose a folder")
        root = self._folders._resolve(path.strip())
        if not root.is_dir():
            raise ApiError("That isn't a folder")
        roots = self.roots()
        if str(root) not in roots:
            self._save_roots(roots + [str(root)])
        return self.rescan()

    def remove_root(self, path) -> dict:
        self._save_roots([r for r in self.roots() if r != path])
        return self.rescan()

    def discover(self) -> list:
        """Folders under your home / drives that hold music, so the person can add them with one click."""
        found, have = [], set(self.roots())
        bases = [Path.home()] + [p for p in (Path("/media"), Path("/mnt"), Path(f"/run/media/{os.environ.get('USER', '')}")) if p.is_dir()]
        for base in bases:
            for dirpath, dirs, files in os.walk(base):
                depth = len(Path(dirpath).relative_to(base).parts)
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP] if depth < 4 else []
                n = sum(1 for f in files if os.path.splitext(f)[1].lower() in AUDIO_EXT)
                if n >= 3 and not any(dirpath == h or dirpath.startswith(h + os.sep) for h in have):
                    found.append({"path": dirpath, "songs": n})
                    dirs[:] = []                 # the parent folder is enough; don't list every album inside it
                if len(found) >= 40:
                    return found
        return found

    # ---- scanning
    @staticmethod
    def _id(path: str) -> str:
        return hashlib.sha1(path.encode("utf-8", "surrogateescape")).hexdigest()[:16]

    def rescan(self) -> dict:
        roots_real, tracks, error = [], [], ""
        for r in self.roots():
            try:
                root = self._folders._resolve(r)
            except ApiError as e:
                error = str(e)
                continue
            if not root.is_dir():
                error = f"{r} is gone."
                continue
            roots_real.append(root)
        seen = set()
        for root in roots_real:
            for base, dirs, names in os.walk(root, followlinks=False):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP)
                for n in sorted(names, key=str.lower):
                    if n.startswith(".") or os.path.splitext(n)[1].lower() not in AUDIO_EXT:
                        continue
                    p = os.path.join(base, n)
                    if os.path.islink(p) or p in seen:
                        continue
                    seen.add(p)
                    title, artist = tags_from_name(os.path.splitext(n)[0])
                    meta = self._meta.get(self._key(p), {})
                    rel = os.path.relpath(base, root)
                    tracks.append({"id": self._id(p), "path": p, "title": meta.get("title") or title, "artist": meta.get("artist") or artist,
                                   "album": meta.get("album", ""), "length": meta.get("length", 0), "folder": "" if rel == "." else rel,
                                   "root": root.name, "ext": os.path.splitext(n)[1][1:].lower(), "_tagged": bool(meta)})
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._tracks = tracks[:MAX_TRACKS]
            self._by_id = {t["id"]: t for t in self._tracks}
            self._roots_real, self._error = roots_real, error
            self._art.clear()
            self.indexed = sum(1 for t in self._tracks if t["_tagged"])
            self.scanning = self.indexed < len(self._tracks)
        if self.scanning:
            threading.Thread(target=self._index, args=(gen,), daemon=True, name="nova-music-index").start()
        return self.get()

    @staticmethod
    def _key(path: str) -> str:
        try:
            st = os.stat(path)
            return f"{path}|{int(st.st_mtime)}|{st.st_size}"
        except OSError:
            return path

    def _index(self, gen: int) -> None:
        """Read tags for songs that have none cached yet (in the background, so the list is usable at once)."""
        pending = [t for t in self._tracks if not t["_tagged"]]
        for i, t in enumerate(pending):
            with self._lock:
                if gen != self._gen:
                    return
            tags = self._tags(t["path"]) or {"title": "", "artist": "", "album": "", "length": 0.0}
            with self._lock:
                if gen != self._gen:
                    return
                self._meta[self._key(t["path"])] = tags
                if tags.get("title"):
                    t["title"] = tags["title"]
                if tags.get("artist"):
                    t["artist"] = tags["artist"]
                t["album"], t["length"], t["_tagged"] = tags.get("album", ""), tags.get("length", 0), True
                self.indexed += 1
            if i % 200 == 199:
                self._save_index()
        with self._lock:
            if gen == self._gen:
                self.scanning = False
        self._save_index()

    def _load_index(self) -> dict:
        try:
            return json.loads(Path(self._index_path).read_text()) if self._index_path else {}
        except (OSError, ValueError):
            return {}

    def _save_index(self) -> None:
        if not self._index_path:
            return
        try:
            tmp = Path(str(self._index_path) + ".tmp")
            with self._lock:
                tmp.write_text(json.dumps(self._meta))
            tmp.replace(self._index_path)
        except OSError:
            pass

    # ---- reading
    def get(self) -> dict:
        with self._lock:
            tracks = [{k: v for k, v in t.items() if k not in ("path", "_tagged")} for t in self._tracks]
            return {"roots": self.roots(), "tracks": tracks, "scanning": self.scanning, "indexed": self.indexed,
                    "truncated": len(self._tracks) >= MAX_TRACKS, "error": self._error}

    def start(self) -> None:
        """Called once at start-up: look through the saved folders in the background."""
        threading.Thread(target=self.rescan, daemon=True, name="nova-music-scan").start()

    def track(self, track_id):
        with self._lock:
            return self._by_id.get(track_id) if isinstance(track_id, str) else None

    def tracks_in_order(self) -> list:
        with self._lock:
            return list(self._tracks)

    def file_for(self, track_id: str):
        """Real path of a scanned song, re-checked to still be a plain file inside a chosen folder; else None."""
        t = self.track(track_id)
        if not t or not os.path.isfile(t["path"]) or os.path.islink(t["path"]):
            return None
        real = Path(os.path.realpath(t["path"]))
        return str(real) if any(r == real or r in real.parents for r in self._roots_real) else None

    def art_for(self, track_id: str):
        """(jpeg bytes, 'image/jpeg') thumbnail of the song's cover: embedded picture first, then a picture in its folder."""
        t = self.track(track_id)
        if not t:
            return None
        with self._lock:
            if track_id in self._art:
                self._art.move_to_end(track_id)
                data = self._art[track_id]
                return (data, "image/jpeg") if data else None
        data = None
        raw = self._picture(t["path"])
        if raw:
            data = self._thumb(raw)
        if not data:
            img = folder_picture(os.path.dirname(t["path"]))
            if img and os.path.getsize(img) <= MAX_IMAGE:
                try:
                    data = self._thumb(Path(img).read_bytes())
                except OSError:
                    data = None
        with self._lock:
            self._art[track_id] = data
            while len(self._art) > 600:
                self._art.popitem(last=False)
        return (data, "image/jpeg") if data else None
