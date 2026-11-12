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
