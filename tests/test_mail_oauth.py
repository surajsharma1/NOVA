import threading
import time
import urllib.request
from urllib.parse import parse_qs, urlsplit

import pytest

from core.mail_oauth import LoopbackReceiver, MailError, PROVIDERS, TokenStore, auth_url, pkce_pair


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k)
    def set(self, k, v): self.d[k] = v
    def delete(self, k): self.d.pop(k, None)


def test_pkce_challenge_matches_verifier():
    import base64, hashlib
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def test_auth_url_carries_pkce_state_and_scopes():
    url = auth_url("google", "cid.apps.googleusercontent.com", "http://localhost:5555", "st4te", "chal")
    parts = urlsplit(url)
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert parts.scheme == "https" and parts.hostname == "accounts.google.com"
    assert q["client_id"] == "cid.apps.googleusercontent.com" and q["state"] == "st4te"
    assert q["code_challenge"] == "chal" and q["code_challenge_method"] == "S256" and q["response_type"] == "code"
    assert q["redirect_uri"] == "http://localhost:5555" and "gmail.modify" in q["scope"]
    assert q["access_type"] == "offline"


def test_unknown_provider_is_refused():
    with pytest.raises(MailError):
        auth_url("yahoo", "x", "http://localhost:1", "s", "c")
    assert set(PROVIDERS) == {"google", "microsoft"}


def _hit(url, results):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            results.append((r.status, r.read().decode()))
    except Exception as e:  # noqa: BLE001
        results.append((getattr(e, "code", 0), str(e)))


def test_loopback_receives_the_code_when_state_matches():
    rx = LoopbackReceiver()
    try:
        res = []
        threading.Timer(0.1, _hit, (f"{rx.redirect_uri}/?state=good&code=abc123", res)).start()
        assert rx.wait("good", timeout=5) == "abc123"
        time.sleep(0.2)
        assert res and res[0][0] == 200
    finally:
        rx.close()


def test_loopback_ignores_a_forged_state_and_keeps_waiting():
    rx = LoopbackReceiver()
    try:
        res = []
        threading.Timer(0.1, _hit, (f"{rx.redirect_uri}/?state=evil&code=stolen", res)).start()
        threading.Timer(0.5, _hit, (f"{rx.redirect_uri}/?state=good&code=real", res)).start()
        assert rx.wait("good", timeout=5) == "real"
    finally:
        rx.close()


def test_loopback_reports_a_denied_sign_in():
    rx = LoopbackReceiver()
    try:
        threading.Timer(0.1, _hit, (f"{rx.redirect_uri}/?state=good&error=access_denied", [])).start()
        with pytest.raises(MailError, match="cancelled|denied"):
            rx.wait("good", timeout=5)
    finally:
        rx.close()


def test_loopback_times_out():
    rx = LoopbackReceiver()
    try:
        with pytest.raises(MailError, match="in time"):
            rx.wait("good", timeout=1)
    finally:
        rx.close()


def test_loopback_only_listens_on_this_computer():
    rx = LoopbackReceiver()
    try:
        assert rx._server.server_address[0] == "127.0.0.1"
    finally:
        rx.close()


def test_token_store_round_trip_and_expiry():
    store = TokenStore(Mem(), now=lambda: 1000.0)
    assert store.load("google") is None
    store.save("google", {"access_token": "a", "refresh_token": "r", "expires_in": 3600}, email="me@example.com")
    t = store.load("google")
    assert (t["access"], t["refresh"], t["email"]) == ("a", "r", "me@example.com")
    assert not store.expired(t)
    assert TokenStore(store._s, now=lambda: 1000.0 + 3600).expired(t)


def test_refresh_keeps_the_old_refresh_token_when_none_is_returned():
    store = TokenStore(Mem(), now=lambda: 0.0)
    store.save("google", {"access_token": "a", "refresh_token": "r", "expires_in": 10}, email="me@example.com")
    store.save("google", {"access_token": "b", "expires_in": 10})
    t = store.load("google")
    assert (t["access"], t["refresh"], t["email"]) == ("b", "r", "me@example.com")


def test_token_store_survives_garbage_and_deletes():
    mem = Mem()
    mem.set("mail_google_token", "{not json")
    store = TokenStore(mem)
    assert store.load("google") is None
    store.save("google", {"access_token": "a", "expires_in": 5})
    store.delete("google")
    assert store.load("google") is None


def test_a_non_ascii_state_is_ignored_not_a_crash():
    rx = LoopbackReceiver()
    try:
        res = []
        threading.Timer(0.1, _hit, (f"{rx.redirect_uri}/?state=%C3%A9&code=x", res)).start()
        threading.Timer(0.4, _hit, (f"{rx.redirect_uri}/?state=good&code=real", res)).start()
        assert rx.wait("good", timeout=5) == "real"
    finally:
        rx.close()


def test_a_silent_client_cannot_stall_the_sign_in():
    import socket
    rx = LoopbackReceiver()
    try:
        stuck = socket.create_connection(("127.0.0.1", int(rx.redirect_uri.rsplit(":", 1)[1])))      # connects, sends nothing
        threading.Timer(0.3, _hit, (f"{rx.redirect_uri}/?state=good&code=ok", [])).start()
        started = time.monotonic()
        assert rx.wait("good", timeout=20) == "ok" and time.monotonic() - started < 15
        stuck.close()
    finally:
        rx.close()


def test_the_loopback_host_name_is_chosen_by_the_caller():
    for host in ("localhost", "127.0.0.1"):
        rx = LoopbackReceiver(host)
        try:
            assert rx.redirect_uri.startswith(f"http://{host}:")
        finally:
            rx.close()


def test_gmail_scopes_cover_the_full_client_and_old_sign_ins_ask_to_reconnect():
    import json
    from core.mail import MailService
    from core.mail_oauth import SCOPE_VERSION
    scope = PROVIDERS["google"]["scope"]
    for needed in ("gmail.modify", "gmail.send", "gmail.labels", "gmail.compose", "contacts"):
        assert f"auth/{needed}" in scope
    assert "https://mail.google.com/" not in scope                      # the full-access scope is deliberately not requested
    store = Mem()
    svc = MailService(Mem(), store, http=lambda *a, **k: (200, {}))
    svc.configure("google", "id", "secret")
    store.set("mail_google_token", json.dumps({"access": "a", "refresh": "r", "expires_at": 9e9, "email": "m@x.com", "v": SCOPE_VERSION - 1}))
    assert svc.status()[0]["needsReconnect"] and svc.status()[0]["connected"]
    store.set("mail_google_token", json.dumps({"access": "a", "refresh": "r", "expires_at": 9e9, "email": "m@x.com", "v": SCOPE_VERSION}))
    assert not svc.status()[0]["needsReconnect"]
