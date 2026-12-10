"""JS <-> Python bridge. The web UI can only call methods registered on the
Dispatcher, with validated arguments. Calls run on worker threads and answer
through the `result` signal, so a slow call never freezes the window."""
import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal, Slot

from core.ai import AiError
from core.bluetooth import BluetoothError
from core.docker_ctl import DockerError
from core.meeting import MeetingError
from core.music import MusicError
from core.storage_files import FileAccessError
from core.storage_jobs import StorageError
from core.deps import DepsError
from core.vault import VaultError
from core.recording import RecordingError
from core.system import CommandError
from core.mail_oauth import MailError
from core.webapps import WebAppError
from core.workflows import WorkflowError

log = logging.getLogger("nova.bridge")
MAX_PAYLOAD = 9_000_000   # background pictures arrive base64-encoded


class ApiError(Exception):
    """Message is safe to show to the user."""


def _int(p: dict, key: str) -> int:
    v = p.get(key)
    if isinstance(v, bool) or not isinstance(v, int):
        raise ApiError(f"'{key}' must be an integer")
    return v


def _str(p: dict, key: str, default=None) -> str:
    v = p.get(key, default)
    if not isinstance(v, str):
        raise ApiError(f"'{key}' must be a string")
    return v


def _bool(p: dict, key: str) -> bool:
    v = p.get(key)
    if not isinstance(v, bool):
        raise ApiError(f"'{key}' must be true or false")
    return v


class Dispatcher:
    FRIENDLY = (ApiError, CommandError, WorkflowError, MeetingError, RecordingError, MusicError, StorageError, FileAccessError, BluetoothError, VaultError, DepsError, AiError, DockerError, WebAppError, MailError)

    def __init__(self):
        self._handlers = {}
        self.gate = None   # optional fn(method) -> error text; applies to calls from the web window only

    def register(self, name: str, fn) -> None:
        self._handlers[name] = fn

    def call(self, name: str, payload, external: bool = False) -> dict:
        if external and self.gate and (denied := self.gate(name)):
            return {"ok": False, "error": denied, "locked": True}
        fn = self._handlers.get(name)
        if fn is None:
            return {"ok": False, "error": f"Unknown method: {name}"}
        if not isinstance(payload, dict):
            return {"ok": False, "error": "Payload must be an object"}
        try:
            return {"ok": True, "data": fn(payload)}
        except self.FRIENDLY as e:
            return {"ok": False, "error": str(e)}
        except sqlite3.Error:
            log.exception("db error in %s", name)
            return {"ok": False, "error": "Database error"}
        except Exception:
            log.exception("unexpected error in %s", name)
            return {"ok": False, "error": "Something went wrong"}


class Bridge(QObject):
    """Exposed to JS as `bridge`: call(id, method, json) -> later result(id, json)."""
    result = Signal(int, str)

    def __init__(self, dispatcher: Dispatcher, parent=None):
        super().__init__(parent)
        self._d = dispatcher
        self._pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="nova-api")

    @Slot(int, str, str)
    def call(self, call_id: int, method: str, payload: str) -> None:
        self._pool.submit(self._run, call_id, method, payload)

    def _run(self, call_id: int, method: str, payload: str) -> None:
        if len(payload) > MAX_PAYLOAD:
            res = {"ok": False, "error": "Payload too large"}
        else:
            try:
                res = self._d.call(method, json.loads(payload or "{}"), external=True)
            except ValueError:
                res = {"ok": False, "error": "Invalid JSON"}
        try:
            self.result.emit(call_id, json.dumps(res))
        except RuntimeError:  # bridge already destroyed during shutdown
            pass

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
