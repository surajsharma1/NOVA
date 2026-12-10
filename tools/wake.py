#!/usr/bin/env python3
"""What the Meta+Space / Ctrl+Alt+Space shortcut runs. Standard library only, so it starts in a few milliseconds: if NOVA is already running it is told
"wake" over its local socket (see instance.py); otherwise NOVA is started with --wake."""
import os
import socket
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_S = 0.3


def socket_path(uid: int | None = None) -> str:
    """Where Qt's QLocalServer("nova-<uid>") puts its socket on Linux."""
    return os.path.join(os.environ.get("TMPDIR") or tempfile.gettempdir(), f"nova-{os.getuid() if uid is None else uid}")


def send_wake(path: str | None = None) -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(TIMEOUT_S)
    try:
        s.connect(path or socket_path())
        s.sendall(b"wake")
        return True
    except OSError:
        return False
    finally:
        s.close()


def main() -> int:
    if send_wake():
        return 0
    os.execv(str(ROOT / "start.sh"), [str(ROOT / "start.sh"), "--wake"])      # not running yet: start it, and it listens as soon as it is up


if __name__ == "__main__":
    sys.exit(main())
