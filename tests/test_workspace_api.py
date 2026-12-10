import pytest

from core.api import build_dispatcher
from core.db import Database


class Boom:
    def __getattr__(self, name):
        raise AssertionError(f"{name} must not be reached with bad input")


@pytest.fixture
def api(tmp_path):
    return build_dispatcher(Database(tmp_path / "n.db"), secrets=type("S", (), {"get": lambda s, k: "", "set": lambda s, k, v: None, "delete": lambda s, k: None, "has": lambda s, k: False})())


@pytest.mark.parametrize("method,payload", [
    ("cal.list", {"provider": "google", "start": "bad", "end": "bad"}),
    ("cal.create", {"provider": "google", "title": "", "start": "2026-11-23T10:00:00Z", "end": "2026-11-23T11:00:00Z"}),
    ("cal.delete", {"provider": "google", "id": "../x"}),
    ("tasks.add", {"provider": "google", "title": " "}),
    ("files.list", {"provider": "yahoo"}),
    ("files.download", {"provider": "google", "id": "a/b"}),
    ("docs.append", {"id": "d1", "text": ""}),
    ("sheets.read", {"id": "s1", "range": "A1;DROP"}),
    ("sheets.write", {"id": "s1", "range": "A1", "values": "nope"}),
])
def test_bad_input_is_a_friendly_error_before_any_network_call(api, method, payload):
    r = api.call(method, payload)
    assert r["ok"] is False and r["error"] and "Something went wrong" not in r["error"]


def test_signed_out_calls_ask_to_sign_in(api):
    r = api.call("tasks.list", {"provider": "google"})
    assert r["ok"] is False and "Sign in" in r["error"]


def test_files_open_only_opens_https(api, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    api.call("files.open", {"url": "file:///etc/passwd"})
    api.call("files.open", {"url": "javascript:alert(1)"})
    api.call("files.open", {"url": "https://docs.google.com/x"})
    api.call("files.open", {"url": "https://evil.example.com/phish"})
    api.call("files.open", {"url": "https://docs.google.com.evil.io/x"})
    api.call("files.open", {"url": "https://contoso.sharepoint.com/a b"})
    api.call("files.open", {"url": "https://contoso.sharepoint.com/doc"})
    assert opened == ["https://docs.google.com/x", "https://contoso.sharepoint.com/doc"]
