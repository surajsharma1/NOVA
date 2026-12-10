from pathlib import Path

import PySide6.QtWidgets  # noqa: F401  (import Qt before webshell)
import pytest

import webshell


@pytest.fixture
def handler(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "index.html").write_text("home")
    (tmp_path / "out" / "notes").mkdir()
    (tmp_path / "out" / "notes" / "index.html").write_text("notes")
    (tmp_path / "secret.txt").write_text("nope")
    return webshell.SchemeHandler(tmp_path / "out")


def test_resolves_pages(handler):
    assert handler._resolve("/").name == "index.html"
    assert handler._resolve("/notes/").parent.name == "notes"
    assert handler._resolve("/notes").parent.name == "notes"


@pytest.mark.parametrize("p", ["/../secret.txt", "/notes/../../secret.txt", "/%2e%2e/secret.txt", "//etc/passwd"])
def test_traversal_blocked(handler, p):
    r = handler._resolve(p)
    assert r is None or Path(r).name != "secret.txt" and "etc" not in str(r)


def test_dev_url_only_loopback(monkeypatch):
    monkeypatch.setenv("NOVA_DEV_URL", "http://evil.com:3000")
    assert webshell.dev_url() is None
    monkeypatch.setenv("NOVA_DEV_URL", "http://127.0.0.1:3000")
    assert webshell.dev_url() == "http://127.0.0.1:3000"


class _FakePage:
    def __init__(self):
        self.states = []

    def setLifecycleState(self, state):
        self.states.append(state)


def test_a_window_hidden_to_the_tray_frees_its_page_and_wakes_it_on_show():
    from PySide6.QtWebEngineCore import QWebEnginePage
    page, visible = _FakePage(), {"now": False}
    d = webshell.PageDiscarder(page, lambda: visible["now"])
    d.fire()                                            # still hidden: freed
    assert page.states == [QWebEnginePage.LifecycleState.Discarded] and d.discarded
    visible["now"] = True
    d.restore()                                         # shown again: back
    assert page.states[-1] == QWebEnginePage.LifecycleState.Active and not d.discarded


def test_a_window_that_came_back_before_the_delay_keeps_its_page():
    page = _FakePage()
    d = webshell.PageDiscarder(page, lambda: True)      # visible (or just minimised): nothing to free
    d.fire()
    assert page.states == [] and not d.discarded
    d.restore()
    assert page.states == []                            # and nothing to wake
