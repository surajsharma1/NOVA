"""Makes NOVA's built-in player a standard MPRIS2 media player on the session bus.

KDE routes the media keys and the play/pause/next/previous buttons of Bluetooth headsets, speakers and car kits to whichever
MPRIS player is active, and BlueZ's `mpris-proxy` shows the same player (title, artist, position) on the Bluetooth device.
Without this service NOVA's player is invisible to both, so those buttons could never reach it.

The service runs on its own thread with its own bus connection. It only calls `LocalPlayer.command()` (thread-safe) and reads
`LocalPlayer.state()` (an immutable snapshot), so it never touches Qt. Changes are announced with PropertiesChanged and Seeked."""
import logging
import math
import os
import re
import threading
import time
from pathlib import Path

from jeepney import DBusAddress, HeaderFields, MessageFlag, MessageType, message_bus, new_error, new_method_return, new_signal
from jeepney.io.blocking import open_dbus_connection

from core.localplayer import LOOPS

log = logging.getLogger("nova.mpris")

BUS_NAME = "org.mpris.MediaPlayer2.nova"
OBJECT_PATH = "/org/mpris/MediaPlayer2"
ROOT_IFACE, PLAYER_IFACE = "org.mpris.MediaPlayer2", "org.mpris.MediaPlayer2.Player"
PROPS_IFACE, INTROSPECT_IFACE, PEER_IFACE = "org.freedesktop.DBus.Properties", "org.freedesktop.DBus.Introspectable", "org.freedesktop.DBus.Peer"
NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"
TRACK_PREFIX = "/org/nova/track/"
POLL_S = 0.2                 # how often changes of the player are looked for (also the longest wait before stopping)
SEEK_TOLERANCE_S = 1.5       # a position further than this from where playback should be counts as a seek
PRIMARY_OWNER, DO_NOT_QUEUE = 1, 4

REPLY_TIMEOUT_S = 5
# Player methods that map one-to-one onto a LocalPlayer command of the same name (a headset's play button sends "Play": resume, never toggle)
TRANSPORT_METHODS = frozenset({"Next", "Previous", "Pause", "PlayPause", "Stop", "Play"})

INTROSPECTION = """<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
 <interface name="org.freedesktop.DBus.Introspectable"><method name="Introspect"><arg direction="out" type="s"/></method></interface>
 <interface name="org.freedesktop.DBus.Peer"><method name="Ping"/></interface>
 <interface name="org.freedesktop.DBus.Properties">
  <method name="Get"><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="out" type="v"/></method>
  <method name="GetAll"><arg direction="in" type="s"/><arg direction="out" type="a{sv}"/></method>
  <method name="Set"><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="v"/></method>
  <signal name="PropertiesChanged"><arg type="s"/><arg type="a{sv}"/><arg type="as"/></signal>
 </interface>
 <interface name="org.mpris.MediaPlayer2">
  <method name="Raise"/><method name="Quit"/>
  <property name="CanQuit" type="b" access="read"/><property name="CanRaise" type="b" access="read"/>
  <property name="HasTrackList" type="b" access="read"/><property name="Identity" type="s" access="read"/>
  <property name="DesktopEntry" type="s" access="read"/><property name="SupportedUriSchemes" type="as" access="read"/>
  <property name="SupportedMimeTypes" type="as" access="read"/>
 </interface>
 <interface name="org.mpris.MediaPlayer2.Player">
  <method name="Next"/><method name="Previous"/><method name="Pause"/><method name="PlayPause"/><method name="Stop"/><method name="Play"/>
  <method name="Seek"><arg direction="in" type="x"/></method>
  <method name="SetPosition"><arg direction="in" type="o"/><arg direction="in" type="x"/></method>
  <method name="OpenUri"><arg direction="in" type="s"/></method>
  <signal name="Seeked"><arg type="x"/></signal>
  <property name="PlaybackStatus" type="s" access="read"/><property name="LoopStatus" type="s" access="readwrite"/>
  <property name="Rate" type="d" access="readwrite"/><property name="Shuffle" type="b" access="readwrite"/>
  <property name="Metadata" type="a{sv}" access="read"/><property name="Volume" type="d" access="readwrite"/>
  <property name="Position" type="x" access="read"/><property name="MinimumRate" type="d" access="read"/>
  <property name="MaximumRate" type="d" access="read"/><property name="CanGoNext" type="b" access="read"/>
  <property name="CanGoPrevious" type="b" access="read"/><property name="CanPlay" type="b" access="read"/>
  <property name="CanPause" type="b" access="read"/><property name="CanSeek" type="b" access="read"/>
  <property name="CanControl" type="b" access="read"/>
 </interface>
</node>
"""

ROOT_PROPERTIES = {
    "CanQuit": ("b", False), "CanRaise": ("b", False), "HasTrackList": ("b", False), "Identity": ("s", "NOVA"),
    "DesktopEntry": ("s", "nova"), "SupportedUriSchemes": ("as", []), "SupportedMimeTypes": ("as", []),
}
WRITABLE = {"Volume", "LoopStatus", "Shuffle"}


def track_path(track_id) -> str:
    """D-Bus object path that stands for a song (the library's id is hex, but anything unexpected is made safe)."""
    safe = re.sub(r"[^A-Za-z0-9_]", "_", str(track_id or ""))
    return TRACK_PREFIX + safe if safe else NO_TRACK


def metadata(state: dict, art_url: str = "") -> dict:
    """The MPRIS Metadata map for the current song (typed as the spec asks: length is int64 microseconds, artist a string list)."""
    md = {"mpris:trackid": ("o", track_path(state.get("id")))}
    if not state.get("id"):
        return md
    md["mpris:length"] = ("x", int(state.get("length", 0) * 1_000_000))
    md["xesam:title"] = ("s", state.get("title", ""))
    md["xesam:artist"] = ("as", [state["artist"]] if state.get("artist") else [])
    md["xesam:album"] = ("s", state.get("album", ""))
    if art_url:
        md["mpris:artUrl"] = ("s", art_url)
    return md


def player_properties(state: dict, art_url: str = "") -> dict:
    """Every property of org.mpris.MediaPlayer2.Player, as {name: (D-Bus type, value)}. Play/pause/next/previous are always
    allowed: a headset button must be able to start the music even when nothing has been played yet."""
    return {
        "PlaybackStatus": ("s", state.get("status", "Stopped")), "LoopStatus": ("s", state.get("loop", "None")),
        "Rate": ("d", 1.0), "MinimumRate": ("d", 1.0), "MaximumRate": ("d", 1.0),
        "Shuffle": ("b", bool(state.get("shuffle", False))), "Metadata": ("a{sv}", metadata(state, art_url)),
        "Volume": ("d", float(state.get("volume", 1.0))), "Position": ("x", int(state.get("position", 0) * 1_000_000)),
        "CanGoNext": ("b", True), "CanGoPrevious": ("b", True), "CanPlay": ("b", True), "CanPause": ("b", True),
        "CanSeek": ("b", bool(state.get("canSeek", False))), "CanControl": ("b", True),
    }


class MprisServer:
    def __init__(self, player, library=None, connect=open_dbus_connection, art_dir=None, clock=time.monotonic):
        self._player, self._library, self._connect, self._clock = player, library, connect, clock
        self._art_dir = Path(art_dir) if art_dir else Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache" / "nova")
        self._conn, self._thread, self._stop = None, None, threading.Event()
        self._sent: dict = {}                    # property values last announced (Position excluded: it changes every moment)
        self._cover = ("", "", None)             # (song id, cover file url, cover file); filled in by a short worker thread
        self._watch = None                       # (position, time, song id) used to notice seeks
        self.running = False

    # ---- lifecycle
    def start(self) -> bool:
        """Claim the bus name and start serving. False (and a log line) if there is no session bus or the name is taken."""
        try:
            conn = self._connect("SESSION")
            reply = conn.send_and_get_reply(message_bus.RequestName(BUS_NAME, DO_NOT_QUEUE), timeout=REPLY_TIMEOUT_S)
        except (OSError, KeyError, TimeoutError) as e:
            log.warning("MPRIS unavailable (no session bus): %s", e)
            return False
        if reply.header.message_type != MessageType.method_return or reply.body[0] != PRIMARY_OWNER:
            log.warning("MPRIS name %s is already in use; media keys will not reach NOVA", BUS_NAME)
            conn.close()
            return False
        self._conn, self._stop = conn, threading.Event()
        self._sent = self._announced()
        self._thread = threading.Thread(target=self._serve, daemon=True, name="nova-mpris")
        self._thread.start()
        self.running = True
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._conn:
            self._conn.close()
        self._conn, self._thread, self.running = None, None, False
        self._drop_cover()

    # ---- the serving loop (own thread)
    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self._conn.receive(timeout=POLL_S)
            except TimeoutError:
                msg = None
            except (OSError, EOFError) as e:
                log.warning("MPRIS connection lost: %s", e)
                break
            try:
                if msg is not None and msg.header.message_type == MessageType.method_call:
                    self._handle(msg)
                self._announce_changes()
            except Exception:  # noqa: BLE001 - a bad client message must never end the service
                log.exception("MPRIS request failed")
        self.running = False

    def _announced(self) -> dict:
        state = self._player.state()
        return {k: v for k, v in player_properties(state, self._cover_url(state)).items() if k != "Position"}

    def _cover_url(self, state: dict) -> str:
        """file:// URL of the playing song's cover (written once per song), or "" when it has none."""
        sid = state.get("id", "")
        if sid != self._cover[0]:
            self._drop_cover()
            self._cover = (sid, "", None)
            if sid and self._library:
                threading.Thread(target=self._load_cover, args=(sid,), daemon=True, name="nova-mpris-cover").start()
        return self._cover[1]

    def _load_cover(self, sid: str) -> None:
        """Worker thread: reading and shrinking a cover can take a moment, which must not delay the media keys."""
        path = self._write_cover(sid)
        if path is None:
            return
        if self._cover[0] == sid:
            self._cover = (sid, path.as_uri(), path)          # announced with the next change check
        else:
            path.unlink(missing_ok=True)                       # the song changed while the cover was being made

    def _write_cover(self, sid: str):
        got = self._library.art_for(sid)
        if not got:
            return None
        path = self._art_dir / f"nova-cover-{re.sub(r'[^A-Za-z0-9]', '', sid)}.jpg"
        try:
            self._art_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(got[0])
        except OSError:
            return None
        return path

    def _drop_cover(self) -> None:
        if self._cover[2]:
            self._cover[2].unlink(missing_ok=True)
        self._cover = ("", "", None)

    def _announce_changes(self) -> None:
        state = self._player.state()
        now = player_properties(state, self._cover_url(state))
        changed = {k: v for k, v in now.items() if k != "Position" and self._sent.get(k) != v}
        if changed:
            self._sent.update(changed)
            self._emit(PROPS_IFACE, "PropertiesChanged", "sa{sv}as", (PLAYER_IFACE, changed, []))
        jumped = self._seek_target(state)
        if jumped is not None:
            self._emit(PLAYER_IFACE, "Seeked", "x", (jumped,))

    def _seek_target(self, state: dict):
        """Microsecond position to announce when playback jumped (the user, a headset or another app seeked), else None."""
        pos, sid, now = state.get("position", 0.0), state.get("id", ""), self._clock()
        last, self._watch = self._watch, (pos, now, sid)
        if last is None or last[2] != sid or not sid:
            return None
        expected = last[0] + (now - last[1] if state.get("status") == "Playing" else 0.0)
        return int(pos * 1_000_000) if abs(pos - expected) > SEEK_TOLERANCE_S else None

    def _emit(self, interface: str, member: str, signature: str, body: tuple) -> None:
        self._conn.send(new_signal(DBusAddress(OBJECT_PATH, bus_name=BUS_NAME, interface=interface), member, signature, body))

    # ---- method calls
    def _handle(self, msg) -> None:
        fields = msg.header.fields
        iface, member = fields.get(HeaderFields.interface, ""), fields[HeaderFields.member]
        try:
            signature, body = self._dispatch(iface, member, msg.body)
        except LookupError:
            reply = new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod", "s", (f"{iface}.{member} is not supported",))
        except PermissionError as e:
            reply = new_error(msg, "org.freedesktop.DBus.Error.PropertyReadOnly", "s", (str(e),))
        except (TypeError, ValueError) as e:
            reply = new_error(msg, "org.freedesktop.DBus.Error.InvalidArgs", "s", (str(e),))
        except Exception as e:  # noqa: BLE001 - the caller still gets an answer instead of waiting for its timeout
            log.exception("MPRIS %s.%s failed", iface, member)
            reply = new_error(msg, "org.freedesktop.DBus.Error.Failed", "s", (str(e),))
        else:
            reply = new_method_return(msg, signature, body)
        if not msg.header.flags & MessageFlag.no_reply_expected:
            self._conn.send(reply)

    def _dispatch(self, iface: str, member: str, args: tuple):
        """Returns (reply signature, reply body). LookupError: unknown call. PermissionError: read-only property."""
        if iface == PROPS_IFACE:
            return self._properties_call(member, args)
        if iface == INTROSPECT_IFACE and member == "Introspect":
            return "s", (INTROSPECTION,)
        if iface == PEER_IFACE and member == "Ping":
            return None, ()
        if iface == ROOT_IFACE and member in ("Raise", "Quit"):
            return None, ()                                   # CanRaise / CanQuit are false: accepted, nothing to do
        if iface == PLAYER_IFACE:
            self._player_call(member, args)
            return None, ()
        raise LookupError(member)

    def _all(self, iface: str) -> dict:
        if iface == ROOT_IFACE:
            return dict(ROOT_PROPERTIES)
        if iface == PLAYER_IFACE:
            state = self._player.state()
            return player_properties(state, self._cover_url(state))
        raise ValueError(f"No such interface {iface}")

    def _properties_call(self, member: str, args: tuple):
        if member == "GetAll":
            return "a{sv}", (self._all(args[0]),)
        if member == "Get":
            props = self._all(args[0])
            if args[1] not in props:
                raise ValueError(f"No such property {args[1]}")
            return "v", (props[args[1]],)
        if member == "Set":
            iface, name, (_, value) = args
            if iface != PLAYER_IFACE or name not in WRITABLE:
                raise PermissionError(f"{name} cannot be changed")
            self._set_property(name, value)
            return None, ()
        raise LookupError(member)

    def _set_property(self, name: str, value) -> None:
        if name == "Volume" and isinstance(value, float) and math.isfinite(value):
            self._player.command("Volume", min(max(value, 0.0), 1.0))
        elif name == "Shuffle" and isinstance(value, bool):
            self._player.command("Shuffle", value)
        elif name == "LoopStatus" and value in LOOPS:
            self._player.command("Loop", value)
        else:
            raise ValueError(f"Invalid value for {name}")

    def _player_call(self, member: str, args: tuple) -> None:
        if member in TRANSPORT_METHODS:
            self._player.command(member)
        elif member == "Seek":
            self._seek_by(args[0])
        elif member == "SetPosition":
            track, micros = args
            if track == track_path(self._player.state().get("id")) and micros >= 0:
                self._player.command("SetPosition", micros / 1_000_000)
        elif member != "OpenUri":                              # OpenUri: NOVA plays its own library only, so it is accepted and ignored
            raise LookupError(member)

    def _seek_by(self, offset_micros: int) -> None:
        state = self._player.state()
        target = max(state.get("position", 0.0) + offset_micros / 1_000_000, 0.0)
        length = state.get("length", 0.0)
        if length and target >= length:
            self._player.command("Next")
        else:
            self._player.command("SetPosition", target)
