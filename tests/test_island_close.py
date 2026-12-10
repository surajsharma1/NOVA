"""Closing the floating island (Esc / mic button) ends the conversation for the service, and Esc is held globally only while the island is open."""
from PySide6.QtCore import QCoreApplication

from assistant import globalkey

_app = QCoreApplication.instance() or QCoreApplication([])


class FakeRun:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def __call__(self, cmd, **_kw):
        method = cmd[6]
        self.calls.append(method)
        out = "ai 1 16777216\n" if method == "setShortcut" else ""
        return type("R", (), {"returncode": 1 if method in self.fail else 0, "stdout": out})()


def test_grab_registers_escape_and_release_frees_it():
    run = FakeRun()
    grab = globalkey.EscapeGrab(run=run)
    assert grab.grab() and grab.held
    assert run.calls == ["doRegister", "setShortcut"]
    grab.release()
    assert not grab.held and run.calls[-2:] == ["setShortcut", "unRegister"]


def test_grab_fails_quietly_without_kglobalaccel():
    grab = globalkey.EscapeGrab(run=FakeRun(fail={"doRegister"}))
    assert not grab.grab() and not grab.held


def test_release_without_grab_does_nothing():
    run = FakeRun()
    globalkey.EscapeGrab(run=run).release()
    assert run.calls == []


def test_closing_the_conversation_tells_the_service_it_ended():
    from tests.test_assistant_reliability import make
    loop, events, _ = make(("hey nova what time is it", -0.2))
    loop.on_segment(__import__("tests.test_assistant_reliability", fromlist=["PCM"]).PCM, 0.0)
    events.clear()
    loop.close_conversation()
    assert ("end", "explicit") in events
