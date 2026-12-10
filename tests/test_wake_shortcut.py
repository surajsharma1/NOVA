import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import wake  # noqa: E402


def test_the_socket_path_matches_the_one_qt_creates():
    assert wake.socket_path(1000).endswith("/nova-1000")


def test_waking_when_nothing_is_running_is_reported_as_false(tmp_path):
    assert wake.send_wake(str(tmp_path / "nothing-here")) is False


def test_a_running_nova_receives_wake_over_its_instance_socket(tmp_path):
    """The real server from instance.py, in its own process, and the real client from tools/wake.py."""
    code = f"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, {str(ROOT)!r})
from PySide6.QtCore import QCoreApplication, QTimer
import instance
app = QCoreApplication([])
got = []
keep = instance.listen({{"wake": lambda: (got.append(1), app.quit())}}, "nova-wake-test-{os.getpid()}")
print("ready", flush=True)
QTimer.singleShot(8000, app.quit)
app.exec()
print("got", len(got), flush=True)
"""
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env={**os.environ, "ELECTRON_RUN_AS_NODE": ""})
    try:
        assert p.stdout.readline().strip() == "ready"
        path = os.path.join(os.environ.get("TMPDIR") or "/tmp", f"nova-wake-test-{os.getpid()}")
        for _ in range(20):
            if os.path.exists(path):
                break
            time.sleep(0.05)
        assert wake.send_wake(path) is True
        assert p.stdout.readline().strip() == "got 1"
    finally:
        p.kill()
