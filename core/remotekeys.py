"""Press keys, type, move the mouse and click in whatever window is in front, the way Wayland allows it: the xdg-desktop-portal RemoteDesktop interface.

The first time, KDE shows a permission dialog ("allow NOVA to control the keyboard and pointer?"). The answer is remembered through a restore token
kept in a private file, so later requests are silent. Callers decide WHAT may be pressed or clicked (see assistant.messenger, assistant.tools)."""
import math
import os
import re
import time
import uuid
from pathlib import Path

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.blocking import open_dbus_connection

PORTAL = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop", interface="org.freedesktop.portal.RemoteDesktop")
PROPS = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop", interface="org.freedesktop.DBus.Properties")
REQUEST_IFACE, SESSION_IFACE = "org.freedesktop.portal.Request", "org.freedesktop.portal.Session"
KEYBOARD, POINTER = 1, 2          # RemoteDesktop device type bits
PERSISTENT = 2                    # remember the permission across sessions
BTN_LEFT = 0x110                  # evdev code of the left mouse button
STEP_PX = 120                     # one relative pointer move is never bigger than this, so the compositor cannot clamp or accelerate it unevenly
MOVE_PAUSE_S, CLICK_PAUSE_S = 0.004, 0.06
KEYSYM_RETURN = 0xFF0D
REQUEST_TIMEOUT_S = 10
CONSENT_TIMEOUT_S = 90            # the user has to read and answer a dialog on the first use


SHIFT, CTRL, ALT, SUPER = 0xFFE1, 0xFFE3, 0xFFE9, 0xFFEB
MODIFIERS = {"ctrl": CTRL, "control": CTRL, "shift": SHIFT, "alt": ALT, "super": SUPER, "meta": SUPER, "win": SUPER, "windows": SUPER}
KEYS = {"enter": 0xFF0D, "return": 0xFF0D, "tab": 0xFF09, "escape": 0xFF1B, "esc": 0xFF1B, "backspace": 0xFF08, "delete": 0xFFFF, "space": 0x20, "up": 0xFF52,
        "down": 0xFF54, "left": 0xFF51, "right": 0xFF53, "home": 0xFF50, "end": 0xFF57, "pageup": 0xFF55, "pagedown": 0xFF56,
        **{f"f{n}": 0xFFBD + n for n in range(1, 13)}}
SHIFTED = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZ~!@#$%^&*()_+{}|:"<>?')
MAX_TYPED_CHARS, KEY_PAUSE_S = 2000, 0.012


def keysym_for_char(ch: str):
    """The X11 keysym for one character, or None for control characters that must not be typed."""
    if ch == "\n":
        return KEYS["enter"]
    if ch == "\t":
        return KEYS["tab"]
    code = ord(ch)
    if code < 0x20 or code == 0x7F or 0x80 <= code < 0xA0:
        return None
    return code if code <= 0xFF else 0x01000000 + code


def text_events(text: str) -> list:
    """[(keysym, needs_shift)] for typing `text`. Characters that cannot be typed (control codes) are dropped."""
    out = []
    for ch in text:
        sym = keysym_for_char(ch)
        if sym is not None:
            out.append((sym, ch in SHIFTED))
    return out


def parse_combo(spec: str):
    """"ctrl+shift+t" / "control and t" / "enter" -> ([modifier keysyms], key keysym). ValueError (safe to say aloud) if it is not a key combination."""
    words = [w for w in re.split(r"[+\s,-]+|\band\b", spec.lower()) if w]
    if not words or len(words) > 5:
        raise ValueError("Tell me which keys, for example control T")
    *mods, key = words
    if any(m not in MODIFIERS for m in mods):
        raise ValueError(f"I don't know the key {next(m for m in mods if m not in MODIFIERS)}")
    keysym = KEYS.get(key) or (ord(key) if len(key) == 1 and key.isascii() and key.isprintable() else None)
    if keysym is None:
        raise ValueError(f"I don't know the key {key}")
    mod_syms = [MODIFIERS[m] for m in mods]
    if CTRL in mod_syms and ALT in mod_syms and (key in ("delete", "backspace") or key.startswith("f") and key[1:].isdigit()):
        raise ValueError("I won't press that combination: it can log you out or switch the screen")
    return list(dict.fromkeys(mod_syms)), keysym


def pointer_steps(dx: float, dy: float, step: int = STEP_PX) -> list:
    """[(sx, sy), ...] small relative moves that add up exactly to (dx, dy)."""
    n = max(1, math.ceil(max(abs(dx), abs(dy)) / step))
    out, done_x, done_y = [], 0.0, 0.0
    for i in range(1, n + 1):
        tx, ty = dx * i / n, dy * i / n
        out.append((tx - done_x, ty - done_y))
        done_x, done_y = tx, ty
    return out


class KeyboardUnavailable(Exception):
    """The message is safe to say aloud."""


def token_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "nova" / "remote_keys.token"


class PortalKeyboard:
    def __init__(self, connect=open_dbus_connection, token_file: Path | None = None):
        self._connect, self._token_file = connect, Path(token_file) if token_file else token_path()

    # ---- remembered permission ----
    def _read_token(self) -> str:
        try:
            return self._token_file.read_text().strip()
        except OSError:
            return ""

    def _write_token(self, token: str) -> None:
        try:
            self._token_file.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(token)
        except OSError:
            pass                                        # the permission then just has to be granted again next time

    def has_permission(self) -> bool:
        return bool(self._read_token())

    # ---- portal plumbing ----
    def _request(self, conn, method: str, signature: str, make_body, timeout: float):
        """Call a portal method that answers through a Request/Response signal. Returns (response code, results dict)."""
        token = "nova" + uuid.uuid4().hex[:12]
        sender = conn.unique_name[1:].replace(".", "_")
        path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface=REQUEST_IFACE, member="Response", path=path)
        conn.send_and_get_reply(message_bus.AddMatch(rule))        # subscribe BEFORE the call, or a fast answer is missed
        with conn.filter(rule) as matches:
            conn.send_and_get_reply(new_method_call(PORTAL, method, signature, make_body(token)))
            try:
                answer = conn.recv_until_filtered(matches, timeout=timeout)
            except TimeoutError:
                raise KeyboardUnavailable("The keyboard permission question was not answered") from None
        code, results = answer.body
        return code, results

    def _open_session(self, conn, consent_timeout: float) -> str:
        code, res = self._request(conn, "CreateSession", "a{sv}",
                                  lambda t: ({"handle_token": ("s", t), "session_handle_token": ("s", "nova" + uuid.uuid4().hex[:10])},), REQUEST_TIMEOUT_S)
        if code != 0 or "session_handle" not in res:
            raise KeyboardUnavailable("This desktop does not allow NOVA to press keys")
        session = res["session_handle"][1]

        def select_options(t):
            opts = {"handle_token": ("s", t), "types": ("u", KEYBOARD | POINTER), "persist_mode": ("u", PERSISTENT)}
            if self._read_token():
                opts["restore_token"] = ("s", self._read_token())
            return (session, opts)
        code, _ = self._request(conn, "SelectDevices", "oa{sv}", select_options, REQUEST_TIMEOUT_S)
        if code != 0:
            raise KeyboardUnavailable("This desktop does not allow NOVA to press keys")
        code, res = self._request(conn, "Start", "osa{sv}", lambda t: (session, "", {"handle_token": ("s", t)}), consent_timeout)
        if code != 0:
            raise KeyboardUnavailable("Keyboard control was not allowed")
        if "restore_token" in res:
            self._write_token(res["restore_token"][1])
        return session

    def _close(self, conn, session: str) -> None:
        try:
            conn.send_and_get_reply(new_method_call(DBusAddress(session, bus_name="org.freedesktop.portal.Desktop", interface=SESSION_IFACE), "Close"))
        except Exception:                               # noqa: BLE001 — closing is best effort
            pass

    # ---- public ----
    def press_return(self, consent_timeout: float = CONSENT_TIMEOUT_S, pause=time.sleep) -> None:
        """Press and release Return. Raises KeyboardUnavailable (safe to say aloud) if the desktop or the user says no."""
        try:
            conn = self._connect()
        except OSError:
            raise KeyboardUnavailable("I can't reach the desktop's input service") from None
        try:
            session = self._open_session(conn, consent_timeout)
            try:
                for state in (1, 0):                    # press, release
                    conn.send_and_get_reply(new_method_call(PORTAL, "NotifyKeyboardKeysym", "oa{sv}iu", (session, {}, KEYSYM_RETURN, state)))
                    pause(0.05)
            finally:
                self._close(conn, session)
        except KeyboardUnavailable:
            raise
        except Exception as e:                          # noqa: BLE001 — D-Bus errors must become a sentence, not a crash
            raise KeyboardUnavailable("Pressing the key failed") from e
        finally:
            conn.close()

    def _press(self, conn, session: str, keysym: int, down: bool) -> None:
        conn.send_and_get_reply(new_method_call(PORTAL, "NotifyKeyboardKeysym", "oa{sv}iu", (session, {}, keysym, 1 if down else 0)))

    def _tap(self, conn, session: str, keysym: int, mods=(), pause=time.sleep) -> None:
        for m in mods:
            self._press(conn, session, m, True)
        self._press(conn, session, keysym, True)
        self._press(conn, session, keysym, False)
        for m in reversed(mods):
            self._press(conn, session, m, False)
        pause(KEY_PAUSE_S)

    def _with_session(self, work, consent_timeout: float = CONSENT_TIMEOUT_S) -> None:
        try:
            conn = self._connect()
        except OSError:
            raise KeyboardUnavailable("I can't reach the desktop's input service") from None
        try:
            session = self._open_session(conn, consent_timeout)
            try:
                work(conn, session)
            finally:
                self._close(conn, session)
        except KeyboardUnavailable:
            raise
        except Exception as e:                          # noqa: BLE001 — D-Bus errors must become a sentence, not a crash
            raise KeyboardUnavailable("Controlling the keyboard or mouse failed") from e
        finally:
            conn.close()

    def type_text(self, text: str, pause=time.sleep) -> int:
        """Type `text` into whatever window has the keyboard focus. Returns how many characters were typed."""
        events = text_events(text[:MAX_TYPED_CHARS])
        if not events:
            raise KeyboardUnavailable("There was nothing to type")

        def work(conn, session):
            for sym, shift in events:
                self._tap(conn, session, sym, (SHIFT,) if shift else (), pause)
        self._with_session(work)
        return len(events)

    def press_keys(self, spec: str, pause=time.sleep) -> None:
        """Press one key or combination ("enter", "ctrl+t") in the focused window. KeyboardUnavailable / ValueError carry a sentence to say aloud."""
        mods, key = parse_combo(spec)
        self._with_session(lambda conn, session: self._tap(conn, session, key, mods, pause))

    # ---- pointer: the portal only gives relative motion without a screen-share stream, so the pointer is first pinned into the top-left
    # corner (the compositor clamps it there) and then travelled to the target in small steps ----
    def _move_to(self, conn, session: str, x: float, y: float, width: int, height: int, pause=time.sleep) -> None:
        def motion(dx, dy):
            conn.send_and_get_reply(new_method_call(PORTAL, "NotifyPointerMotion", "oa{sv}dd", (session, {}, float(dx), float(dy))))
            pause(MOVE_PAUSE_S)
        for dx, dy in pointer_steps(-(width + STEP_PX), -(height + STEP_PX)):
            motion(dx, dy)
        for dx, dy in pointer_steps(x, y):
            motion(dx, dy)

    def _click(self, conn, session: str, button: int = BTN_LEFT, pause=time.sleep) -> None:
        for state in (1, 0):
            conn.send_and_get_reply(new_method_call(PORTAL, "NotifyPointerButton", "oa{sv}iu", (session, {}, button, state)))
            pause(CLICK_PAUSE_S)

    def move_pointer(self, x: float, y: float, width: int, height: int, pause=time.sleep) -> None:
        """Put the pointer at (x, y) on a screen of width x height pixels, without clicking."""
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("That point is not on the screen")
        self._with_session(lambda conn, session: self._move_to(conn, session, x, y, width, height, pause))

    def click_at(self, x: float, y: float, width: int, height: int, pause=time.sleep) -> None:
        """Move to (x, y) and click the left button there. ValueError / KeyboardUnavailable carry a sentence that is safe to say aloud."""
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("That point is not on the screen")

        def work(conn, session):
            self._move_to(conn, session, x, y, width, height, pause)
            pause(0.05)
            self._click(conn, session, BTN_LEFT, pause)
        self._with_session(work)

    def grant(self, consent_timeout: float = CONSENT_TIMEOUT_S) -> None:
        """Ask for the keyboard permission once, on purpose (shows the desktop's dialog) and press nothing. Raises KeyboardUnavailable."""
        try:
            conn = self._connect()
        except OSError:
            raise KeyboardUnavailable("I can't reach the desktop's input service") from None
        try:
            self._close(conn, self._open_session(conn, consent_timeout))
        finally:
            conn.close()

    def probe(self) -> bool:
        """True if the portal answers CreateSession and SelectDevices (no permission dialog is shown until Start, which this never calls)."""
        try:
            conn = self._connect()
        except OSError:
            return False
        try:
            code, res = self._request(conn, "CreateSession", "a{sv}",
                                      lambda t: ({"handle_token": ("s", t), "session_handle_token": ("s", "nova" + uuid.uuid4().hex[:10])},), REQUEST_TIMEOUT_S)
            if code != 0:
                return False
            session = res["session_handle"][1]
            code, _ = self._request(conn, "SelectDevices", "oa{sv}", lambda t: (session, {"handle_token": ("s", t), "types": ("u", KEYBOARD)}), REQUEST_TIMEOUT_S)
            self._close(conn, session)
            return code == 0
        except Exception:                               # noqa: BLE001
            return False
        finally:
            conn.close()
