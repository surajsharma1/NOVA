"""API-key storage. Prefers the desktop keyring (KWallet/Secret Service); falls back to a 0600 file.
Keys are never returned to the UI (only whether one is set) and never logged."""
import json
import os
from pathlib import Path

SERVICE = "nova-ai"


def _fallback_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "nova" / "secrets.json"


class SecretStore:
    def __init__(self, backend=None, fallback_path=None):
        self._backend, self._path, self.backend_name = backend, Path(fallback_path or _fallback_path()), "keyring"
        if backend is None:
            try:
                import keyring
                self._backend = keyring
            except Exception:  # noqa: BLE001 - keyring missing/broken: use the file
                self._backend, self.backend_name = None, "file"

    # ---- file fallback (owner-only)
    def _read(self) -> dict:
        try:
            return json.loads(self._path.read_text())
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)

    def _use_file(self):
        self._backend, self.backend_name = None, "file"

    def get(self, name: str):
        if self._backend is not None:
            try:
                v = self._backend.get_password(SERVICE, name)
                if v:
                    return v
            except Exception:  # noqa: BLE001
                self._use_file()
        return self._read().get(name)

    def set(self, name: str, value: str) -> None:
        if self._backend is not None:
            try:
                self._backend.set_password(SERVICE, name, value)
                return
            except Exception:  # noqa: BLE001
                self._use_file()
        data = self._read()
        data[name] = value
        self._write(data)

    def delete(self, name: str) -> None:
        if self._backend is not None:
            try:
                self._backend.delete_password(SERVICE, name)
            except Exception:  # noqa: BLE001
                pass
        data = self._read()
        if data.pop(name, None) is not None:
            self._write(data)

    def has(self, name: str) -> bool:
        return bool(self.get(name))
