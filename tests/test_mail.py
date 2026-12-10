import base64
import json

import pytest

from core.mail import MailService, gmail_body, strip_html
from core.mail_oauth import MailError


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k, "")
    def set(self, k, v): self.d[k] = v
    def delete(self, k): self.d.pop(k, None)


class FakeHttp:
    """Routes (method, url-prefix) -> response; records calls."""
    def __init__(self): self.routes, self.calls = [], []
    def on(self, method, prefix, status=200, body=None):
        self.routes.append((method, prefix, status, body if body is not None else {}))
    def __call__(self, method, url, headers=None, form=None, body=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "form": form, "body": body})
        for m, prefix, status, resp in self.routes:
            if m == method and url.startswith(prefix):
                return status, (resp(self.calls[-1]) if callable(resp) else resp)
        raise AssertionError(f"unexpected {method} {url}")


def b64(text): return base64.urlsafe_b64encode(text.encode()).decode()


@pytest.fixture
def env():
    settings, secrets, http = Mem(), Mem(), FakeHttp()
    svc = MailService(settings, secrets, http=http, open_url=lambda u: None, now=lambda: 1000.0)
    return svc, settings, secrets, http


def connect(svc, secrets, name="google"):
    svc.configure(name, "client-id", "client-secret" if name == "google" else "")
    secrets.set(f"mail_{name}_token", json.dumps({"access": "tok", "refresh": "ref", "expires_at": 9999.0, "email": "me@example.com"}))


def test_status_reflects_setup_and_sign_in(env):
    svc, _, secrets, _ = env
    assert [(s["id"], s["configured"], s["connected"]) for s in svc.status()] == [("google", False, False), ("microsoft", False, False)]
    connect(svc, secrets)
    g = svc.status()[0]
    assert g["configured"] and g["connected"] and g["email"] == "me@example.com"
    assert "client-secret" not in json.dumps(svc.status())          # secrets never reach the UI


def test_configure_validates_and_google_needs_a_secret(env):
    svc, *_ = env
    with pytest.raises(MailError):
        svc.configure("google", "", "x")
    with pytest.raises(MailError):
        svc.configure("google", "id", "")
    svc.configure("microsoft", "id", "")           # Microsoft public clients need no secret


def test_disconnect_forgets_the_tokens(env):
    svc, _, secrets, _ = env
    connect(svc, secrets)
    svc.disconnect("google")
    assert not svc.status()[0]["connected"]


def test_calls_need_a_sign_in(env):
    svc, *_ = env
    with pytest.raises(MailError, match="Sign in"):
        svc.list("google")


def test_gmail_list_normalises_messages(env):
    svc, _, secrets, http = env
    connect(svc, secrets)
    http.on("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages?", body={"messages": [{"id": "m1"}], "nextPageToken": "n2"})
    http.on("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages/m1?", body={
        "id": "m1", "snippet": "hello &amp; bye", "labelIds": ["INBOX", "UNREAD"], "internalDate": "1700000000000",
        "payload": {"headers": [{"name": "From", "value": "Ann <ann@x.com>"}, {"name": "Subject", "value": "Hi"}]}})
    out = svc.list("google", query="from:ann")
    assert out["next"] == "n2"
    m = out["messages"][0]
    assert (m["id"], m["from"], m["subject"], m["unread"]) == ("m1", "Ann <ann@x.com>", "Hi", True)
    assert m["snippet"] == "hello & bye" and m["date"].startswith("2023-11-14")
    assert "q=from%3Aann" in http.calls[0]["url"]
    assert http.calls[0]["headers"]["Authorization"] == "Bearer tok"


def test_gmail_body_prefers_plain_text_and_strips_html():
    plain = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/html", "body": {"data": b64("<b>html</b>")}},
        {"mimeType": "text/plain", "body": {"data": b64("plain text")}}]}
    assert gmail_body(plain) == "plain text"
    only_html = {"mimeType": "text/html", "body": {"data": b64("<p>Hi<script>alert(1)</script> <a href='x'>there</a></p><style>p{}</style>")}}
    assert gmail_body(only_html) == "Hi there"
    assert strip_html("a<br>b") == "a\nb"


def test_gmail_get_message_returns_body(env):
    svc, _, secrets, http = env
    connect(svc, secrets)
    http.on("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages/abc?format=full", body={
        "id": "abc", "labelIds": [], "internalDate": "0", "payload": {"mimeType": "text/plain", "body": {"data": b64("body!")},
        "headers": [{"name": "To", "value": "me@example.com"}, {"name": "Subject", "value": "S"}]}})
    m = svc.get("google", "abc")
    assert m["body"] == "body!" and m["to"] == "me@example.com"


def test_ids_are_checked_before_reaching_a_url(env):
    svc, _, secrets, _ = env
    connect(svc, secrets)
    for bad in ("../x", "a/b", "a?b", "", "x" * 400):
        with pytest.raises(MailError):
            svc.get("google", bad)


def test_gmail_send_builds_a_raw_message(env):
    svc, _, secrets, http = env
    connect(svc, secrets)
    http.on("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", body={"id": "sent1"})
    svc.send("google", "bob@example.com", "Subject here", "Body here")
    raw = base64.urlsafe_b64decode(json.loads(http.calls[0]["body"])["raw"] + "==").decode()
    assert "To: bob@example.com" in raw and "Subject: Subject here" in raw and "From: me@example.com" in raw and "Body here" in raw


@pytest.mark.parametrize("to,subject", [("not-an-email", "s"), ("a@b.com\nBcc: x@y.com", "s"), ("a@b.com", "s\nBcc: x@y.com")])
def test_send_refuses_bad_addresses_and_header_injection(env, to, subject):
    svc, _, secrets, http = env
    connect(svc, secrets)
    with pytest.raises(MailError):
        svc.send("google", to, subject, "x")
    assert not http.calls


def test_outlook_list_get_send_and_trash(env):
    svc, _, secrets, http = env
    connect(svc, secrets, "microsoft")
    http.on("GET", "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages?", body={"value": [
        {"id": "o1", "subject": "Hello", "bodyPreview": "pre", "isRead": False, "receivedDateTime": "2024-01-02T03:04:05Z",
         "from": {"emailAddress": {"name": "Zed", "address": "zed@x.com"}}}], "@odata.nextLink": "https://graph.microsoft.com/v1.0/next?x=1"})
    out = svc.list("microsoft")
    assert out["messages"][0] == {"id": "o1", "from": "Zed <zed@x.com>", "subject": "Hello", "snippet": "pre", "date": "2024-01-02T03:04:05Z", "unread": True}
    assert out["next"].startswith("https://graph.microsoft.com/")

    http.on("GET", "https://graph.microsoft.com/v1.0/me/messages/o1?", body={
        "id": "o1", "subject": "Hello", "bodyPreview": "", "isRead": True, "receivedDateTime": "", "body": {"content": "full text"},
        "from": {"emailAddress": {"address": "zed@x.com"}}, "toRecipients": [{"emailAddress": {"address": "me@example.com"}}]})
    assert svc.get("microsoft", "o1")["body"] == "full text"

    http.on("POST", "https://graph.microsoft.com/v1.0/me/sendMail", status=202)
    svc.send("microsoft", "bob@example.com", "S", "B")
    sent = json.loads(http.calls[-1]["body"])
    assert sent["message"]["toRecipients"][0]["emailAddress"]["address"] == "bob@example.com"

    http.on("POST", "https://graph.microsoft.com/v1.0/me/messages/o1/move", body={})
    svc.trash("microsoft", "o1")
    assert json.loads(http.calls[-1]["body"]) == {"destinationId": "deleteditems"}


def test_expired_token_is_refreshed_once_and_saved(env):
    svc, _, secrets, http = env
    connect(svc, secrets)
    secrets.set("mail_google_token", json.dumps({"access": "old", "refresh": "ref", "expires_at": 5.0, "email": "me@example.com"}))
    http.on("POST", "https://oauth2.googleapis.com/token", body={"access_token": "fresh", "expires_in": 3600})
    http.on("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages?", body={})
    svc.list("google")
    assert http.calls[0]["form"]["grant_type"] == "refresh_token" and http.calls[0]["form"]["client_secret"] == "client-secret"
    assert http.calls[1]["headers"]["Authorization"] == "Bearer fresh"
    assert json.loads(secrets.get("mail_google_token"))["refresh"] == "ref"


def test_api_errors_become_friendly_messages(env):
    svc, _, secrets, http = env
    connect(svc, secrets)
    http.on("GET", "https://gmail.googleapis.com/", status=403, body={"error": {"message": "Gmail API has not been used in project 1 before"}})
    with pytest.raises(MailError, match="Gmail API"):
        svc.list("google")
    http.routes.clear()
    http.on("GET", "https://gmail.googleapis.com/", status=401, body={})
    http.on("POST", "https://oauth2.googleapis.com/token", status=400, body={"error": "invalid_grant"})
    with pytest.raises(MailError, match="Sign in"):
        svc.list("google")
    assert not svc.status()[0]["connected"]           # a dead refresh token logs the account out cleanly


def test_connect_runs_the_whole_flow(env):
    svc, _, secrets, http = env
    svc.configure("google", "client-id", "client-secret")
    opened = []

    class Rx:
        redirect_uri = "http://localhost:4242"
        def __init__(self, host=None): opened.append(("host", host))
        def wait(self, state, timeout=180): opened.append(("state", state)); return "the-code"
        def close(self): opened.append("closed")

    svc._receiver = Rx
    svc._open = lambda u: opened.append(u)
    http.on("POST", "https://oauth2.googleapis.com/token", body={"access_token": "a", "refresh_token": "r", "expires_in": 3600})
    http.on("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile", body={"emailAddress": "me@example.com"})
    status = svc.connect("google")
    assert status["connected"] and status["email"] == "me@example.com"
    urls = [o for o in opened if isinstance(o, str) and o.startswith("https://")]
    assert urls[0].startswith("https://accounts.google.com/") and "closed" in opened and ("host", "127.0.0.1") in opened       # Google gets the numeric loopback address
    form = http.calls[0]["form"]
    assert form["code"] == "the-code" and form["redirect_uri"] == "http://localhost:4242" and form["code_verifier"] and form["client_secret"] == "client-secret"


def test_connect_without_setup_explains_what_is_missing(env):
    svc, *_ = env
    with pytest.raises(MailError, match="client ID"):
        svc.connect("google")


def test_the_http_layer_never_follows_a_redirect_with_the_token():
    import http.server, threading, urllib.error
    from core.mail import NoRedirect
    import urllib.request

    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/start":
                self.send_response(302); self.send_header("Location", "/stolen"); self.end_headers()
            else:
                self.send_response(200); self.end_headers()
        def log_message(self, *a): pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/start", headers={"Authorization": "Bearer secret"})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.build_opener(NoRedirect).open(req, timeout=5)
        assert seen == ["/start"]
    finally:
        srv.shutdown()
