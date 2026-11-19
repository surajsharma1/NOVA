"""Media players (MPRIS: Elisa, Spotify, browsers…) via busctl, plus a real audio spectrum from the
system's output monitor. No network; album art is only read from files under your home folder."""
import base64
import json
import math
import mimetypes
import os
import re
import shlex
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse
from core.deps import resolve
from core.mpris import BUS_NAME as NOVA_BUS

BUS_NAME = re.compile(r"^org\.mpris\.MediaPlayer2\.[A-Za-z0-9_.-]{1,120}$")
OBJ, PLAYER = "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player"
TRACK_ID = re.compile(r"^/[A-Za-z0-9_/]{1,200}$")
ART_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_ART = 6 * 1024 * 1024


class MusicError(ValueError):
    """Message is safe to show to the user."""


DEFAULT_PREFS = {"style": "bars", "barCount": 48, "sensitivity": 1.0, "smoothing": 0.7, "colorMode": "art",
                 "customColor": "#7C5CFF", "mirror": True, "glow": True, "showArt": True, "reactive": True}
STYLES = ("bars", "wave", "orb", "rings", "vinyl")


def validate_prefs(p) -> dict:
    """Merge user prefs over defaults, enforcing types and ranges; unknown keys are dropped."""
    if not isinstance(p, dict):
        raise MusicError("Preferences must be an object")
    out = dict(DEFAULT_PREFS)
    for k, v in p.items():
        if k not in DEFAULT_PREFS:
            continue
        d = DEFAULT_PREFS[k]
        if k == "style" and v in STYLES:
            out[k] = v
        elif k == "colorMode" and v in ("art", "accent", "custom"):
            out[k] = v
        elif k == "customColor" and isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            out[k] = v
        elif isinstance(d, bool) and isinstance(v, bool):
            out[k] = v
        elif k == "barCount" and isinstance(v, int) and not isinstance(v, bool) and 8 <= v <= 64:
            out[k] = v
        elif k in ("sensitivity", "smoothing") and isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = min(max(float(v), 0.1 if k == "sensitivity" else 0.0), 3.0 if k == "sensitivity" else 0.95)
        else:
            raise MusicError(f"Invalid value for '{k}'")
    return out


def art_data_url(art_url: str, home=None):
    """Return a data: URL for a local image under home, else None."""
    u = urlparse(art_url or "")
    if u.scheme != "file":
        return None
    try:
        path = Path(unquote(u.path)).resolve()
        root = Path(home or Path.home()).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in ART_EXT or not path.is_file():
            return None
        if path.stat().st_size > MAX_ART:
            return None
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    except OSError:
        return None


AUDIO_EXT = {".flac", ".mp3", ".m4a", ".ogg", ".opus", ".wav", ".aac", ".wma", ".mp4"}
COVER_NAMES = {"cover", "folder", "front", "albumart", "album", "artwork"}


def track_art(track_url: str, run=subprocess.run):
    """Cover for the playing file: a cover/folder image next to it, else the picture embedded in the file.
    Only the track's own folder / the track itself is read; result is a data: URL (or None)."""
    u = urlparse(track_url or "")
    if u.scheme != "file":
        return None
    try:
        path = Path(unquote(u.path)).resolve()
        if path.suffix.lower() not in AUDIO_EXT or not path.is_file():
            return None
        for p in sorted(path.parent.iterdir()):
            if p.stem.lower() in COVER_NAMES and p.suffix.lower() in ART_EXT and p.is_file() and not p.is_symlink() \
                    and p.stat().st_size <= MAX_ART:
                return f"data:{mimetypes.guess_type(p.name)[0] or 'image/jpeg'};base64," + base64.b64encode(p.read_bytes()).decode()
    except OSError:
        return None
    try:   # embedded picture (FLAC/MP3/M4A attached image)
        r = run([resolve("ffmpeg"), "-v", "error", "-i", str(path), "-an", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
                capture_output=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode == 0 and 200 < len(r.stdout) <= MAX_ART:
        return "data:image/jpeg;base64," + base64.b64encode(r.stdout).decode()
    return None


def _val(prop):  # busctl --json: {"type": "s", "data": ...}
    return prop.get("data") if isinstance(prop, dict) else prop


class MusicClient:
    def __init__(self, run=subprocess.run, spawn=None):
        self._run, self._spawn, self._bus = run, spawn, None
        self.selected = None   # the player the person picked; None = automatic (whichever is playing, else the first)

    def _busctl(self, *args, timeout=2):
        try:
            r = self._run(["busctl", "--user", *args], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            raise MusicError("Could not talk to the session bus")
        if r.returncode != 0:
            raise MusicError("Could not reach the music player")
        return r.stdout

    def buses(self) -> list:
        try:
            out = self._busctl("list", "--no-legend")
        except MusicError:
            return []
        names = [ln.split()[0] for ln in out.splitlines() if ln.split()]
        # NOVA's own web view (chromium.instance<pid>) and NOVA's built-in player (shown as "My folder") aren't external players
        return [n for n in names if BUS_NAME.match(n) and n != NOVA_BUS and not n.endswith(f".chromium.instance{os.getpid()}")]

    def player(self):
        buses = self.buses()
        if self.selected in buses:
            return self.selected
        if len(buses) > 1:
            playing = next((b for b in buses if self._status(b) == "Playing"), None)
            if playing:
                return playing
        return (buses or [None])[0]

    def _status(self, bus: str) -> str:
        try:
            return str(_val(json.loads(self._busctl("--json=short", "get-property", bus, OBJ, PLAYER, "PlaybackStatus"))))
        except (MusicError, ValueError):
            return ""

    def select(self, bus) -> None:
        """Choose which running player NOVA shows and controls (only a name currently on the bus is accepted)."""
        if bus is not None and (not isinstance(bus, str) or bus not in self.buses()):
            raise MusicError("That player isn't running any more.")
        self.selected = bus

    def _identity(self, bus: str) -> str:
        try:
            raw = json.loads(self._busctl("--json=short", "get-property", bus, OBJ, "org.mpris.MediaPlayer2", "Identity"))
            name = str(raw.get("data", ""))
        except (MusicError, ValueError, AttributeError):
            name = ""
        return name or bus.split(".", 3)[-1].split(".")[0].title()

    def players(self) -> list:
        """Every player on the bus with what it is doing now, for the player cards."""
        chosen, out = self.player(), []
        for bus in self.buses():
            st = self._read(bus)
            out.append({"bus": bus, "name": self._identity(bus), "status": st.get("status", "Stopped") if st else "Stopped",
                        "title": st.get("title", "") if st else "", "artist": st.get("artist", "") if st else "", "selected": bus == chosen})
        return out

    def state(self) -> dict:
        bus = self.player()
        if not bus:
            return {"online": False}
        return self._read(bus) or {"online": False}

    def _read(self, bus: str):
        try:
            raw = json.loads(self._busctl("--json=short", "call", bus, OBJ, "org.freedesktop.DBus.Properties",
                                          "GetAll", "s", PLAYER))
            props = {k: _val(v) for k, v in raw["data"][0].items()}
        except (MusicError, ValueError, KeyError, IndexError):
            return None
        md_raw = props.get("Metadata") or {}
        md_raw = md_raw[0] if isinstance(md_raw, list) else md_raw   # busctl nests a{sv} as a plain dict
        md = {k: _val(v) for k, v in md_raw.items()}
        artist = md.get("xesam:artist") or []
        art = md.get("mpris:artUrl") or ""
        return {
            "online": True, "bus": bus, "status": props.get("PlaybackStatus", "Stopped"),
            "title": md.get("xesam:title", ""), "artist": ", ".join(artist) if isinstance(artist, list) else str(artist),
            "album": md.get("xesam:album", ""), "length": (md.get("mpris:length") or 0) / 1e6,
            "position": (props.get("Position") or 0) / 1e6, "volume": props.get("Volume", 1.0),
            "shuffle": bool(props.get("Shuffle", False)), "loop": props.get("LoopStatus", "None"),
            "canShuffle": "Shuffle" in props, "canLoop": "LoopStatus" in props,
            "trackId": md.get("mpris:trackid", ""), "artKey": f"{art}|{md.get('xesam:url', '')}|{md.get('xesam:title', '')}",
            "artUrl": art, "url": md.get("xesam:url", ""), "canSeek": bool(props.get("CanSeek", False)),
        }

    # ---- commands (all arguments validated; fixed method names)
    def command(self, name: str, value=None) -> None:
        bus = self.player()
        if not bus:
            raise MusicError("No music player is running")
        call = lambda *a: self._busctl("call", bus, OBJ, PLAYER, *a)  # noqa: E731
        num = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        if name in ("PlayPause", "Next", "Previous", "Play", "Pause", "Stop"):
            call(name)
        elif name == "Seek" and num:
            call("Seek", "x", str(int(max(-3600, min(3600, value)) * 1e6)))
        elif name == "SetPosition" and num and value >= 0:
            tid = self.state().get("trackId", "")
            if not TRACK_ID.match(tid):
                raise MusicError("Cannot seek this track")
            call("SetPosition", "ox", tid, str(int(value * 1e6)))
        elif name == "Volume" and num:
            self._busctl("set-property", bus, OBJ, PLAYER, "Volume", "d", f"{min(max(value, 0), 1):.3f}")
        elif name == "Shuffle" and isinstance(value, bool):
            self._busctl("set-property", bus, OBJ, PLAYER, "Shuffle", "b", "true" if value else "false")
        elif name == "Loop" and value in ("None", "Track", "Playlist"):
            self._busctl("set-property", bus, OBJ, PLAYER, "LoopStatus", "s", value)
        else:
            raise MusicError("Unsupported command")

    def open_player(self, app_id=None) -> None:
        """Start one of the installed music players (by the id from installed_players()); with none given, the first one found."""
        if self._spawn is None:
            from core.system import spawn
            self._spawn = spawn
        found = installed_players()
        app = next((a for a in found if a["id"] == app_id), None) if app_id else (found[0] if found else None)
        if not app:
            raise MusicError("No music player is installed. Install one (Elisa, VLC, Rhythmbox…) or open Spotify or a browser tab.")
        self._spawn(app["argv"])


DESKTOP_DIRS = ("/usr/share/applications", "/usr/local/share/applications", "/var/lib/flatpak/exports/share/applications",
                "/var/lib/snapd/desktop/applications", "~/.local/share/applications", "~/.local/share/flatpak/exports/share/applications")
FIELD_CODE = re.compile(r"^%[a-zA-Z%]$")


def _desktop_entry(path: Path):
    """The [Desktop Entry] keys of a .desktop file (no translations), or {}."""
    out, inside = {}, False
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("["):
                if inside:
                    break
                inside = line == "[Desktop Entry]"
            elif inside and "=" in line and not line.startswith("#"):
                k, _, v = line.partition("=")
                out.setdefault(k.strip(), v.strip())
    except OSError:
        return {}
    return out


def installed_players(dirs=DESKTOP_DIRS) -> list:
    """Audio players installed on this computer, found from the desktop menu entries (any player, not a fixed list)."""
    seen, out = set(), []
    for d in dirs:
        base = Path(d).expanduser()
        try:
            files = sorted(base.glob("*.desktop"))
        except OSError:
            continue
        for f in files:
            if f.stem in seen:
                continue
            e = _desktop_entry(f)
            cats = {c for c in e.get("Categories", "").split(";") if c}
            if e.get("Type") != "Application" or e.get("NoDisplay") == "true" or e.get("Hidden") == "true" or not e.get("Exec"):
                continue
            if not ({"Player", "Music"} & cats and ({"Audio", "AudioVideo", "Music"} & cats)):
                continue
            try:
                argv = [a for a in shlex.split(e["Exec"]) if not FIELD_CODE.match(a)]
            except ValueError:
                continue
            if not argv or not (os.path.isabs(argv[0]) and os.access(argv[0], os.X_OK) or _which(argv[0])):
                continue
            seen.add(f.stem)
            out.append({"id": f.stem, "name": e.get("Name", f.stem), "argv": argv})
    out.sort(key=lambda a: a["name"].lower())
    return out


def _which(name: str):
    import shutil
    return shutil.which(name)


# ---------------- real audio spectrum ----------------
RATE, FRAME, N_BANDS = 22050, 2048, 64


def bands_from_pcm(pcm: bytes, n_bands: int = N_BANDS, rate: int = RATE):
    """16-bit mono PCM -> n log-spaced band levels in 0..1."""
    import numpy as np
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    if len(x) < 256:
        return [0.0] * n_bands
    mag = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / (len(x) / 2)
    freqs = np.fft.rfftfreq(len(x), 1 / rate)
    edges = np.geomspace(40, min(12000, rate / 2 - 1), n_bands + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = (freqs >= lo) & (freqs < hi)
        v = float(mag[sel].max()) if sel.any() else float(mag[np.searchsorted(freqs, lo)])
        out.append(min(max((20 * math.log10(v + 1e-9) + 78) / 58, 0.0), 1.0))
    return out


class SpectrumService:
    """Captures the output monitor only while the UI keeps polling; stops itself when idle."""

    def __init__(self, monitor_fn, popen=subprocess.Popen, idle_s: float = 4.0):
        self._monitor_fn, self._popen, self._idle = monitor_fn, popen, idle_s
        self._lock, self._thread, self._levels = threading.Lock(), None, [0.0] * N_BANDS
        self._last_poll, self._active, self._error = 0.0, False, ""

    def poll(self) -> dict:
        with self._lock:
            self._last_poll = time.monotonic()
            if not (self._thread and self._thread.is_alive()):
                self._thread = threading.Thread(target=self._capture, daemon=True, name="spectrum")
                self._thread.start()
            return {"active": self._active, "levels": [round(v, 3) for v in self._levels], "error": self._error}

    def _capture(self):
        cmd = [resolve("ffmpeg"), "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer", "-f", "pulse",
               "-i", self._monitor_fn(), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
        try:
            p = self._popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        except OSError:
            self._error, self._active = "ffmpeg is not available", False
            return
        self._active, self._error = True, ""      # the old error stays visible until capture really works again
        try:
            while time.monotonic() - self._last_poll < self._idle:
                chunk = p.stdout.read(FRAME * 2)
                if not chunk:
                    self._error = "Audio capture ended"
                    break
                new = bands_from_pcm(chunk)
                self._levels = [max(n, o * 0.82) for n, o in zip(new, self._levels)]  # fast attack, soft release
        except Exception as e:  # noqa: BLE001 - background thread must never raise
            self._error = f"Audio capture failed: {e}"
        finally:
            self._active = False
            self._levels = [0.0] * N_BANDS
            try:
                p.terminate()
            except OSError:
                pass
