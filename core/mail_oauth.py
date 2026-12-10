"""Sign-in for NOVA's Mail page: the standard "installed app" OAuth flow (PKCE + a one-shot loopback address on this computer).

The sign-in page opens in your normal browser (Google forbids embedded sign-in), you approve, and the browser hands a one-time code back to a
tiny server that listens on 127.0.0.1 only for that single sign-in. Tokens are kept in the desktop keyring (see core.secrets), never sent to the UI."""
import base64
import hashlib
import hmac
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

PROVIDERS = {
    "google": {
        "name": "Gmail", "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
        "scope": "openid email " + " ".join("https://www.googleapis.com/auth/" + x for x in (
            "gmail.modify", "gmail.send", "gmail.labels", "gmail.compose", "calendar", "drive", "spreadsheets", "documents", "contacts", "tasks")),
        "extra": {"access_type": "offline", "prompt": "consent"}, "needs_secret": True,
    },
    "microsoft": {
        "name": "Outlook", "auth": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scope": "offline_access openid email User.Read Mail.ReadWrite Mail.Send Calendars.ReadWrite Files.ReadWrite Contacts.Read Tasks.ReadWrite", "extra": {"prompt": "select_account"}, "needs_secret": False,
    },
}
EXPIRY_MARGIN = 60   # refresh a minute early
SCOPE_VERSION = 4    # bump when PROVIDERS' scopes grow: older sign-ins keep working for what they had, and the UI asks to reconnect


class MailError(Exception):
    """Message is safe to show to the user."""


def provider(name: str) -> dict:
    if name not in PROVIDERS:
        raise MailError("Choose Gmail or Outlook")
    return PROVIDERS[name]


def pkce_pair() -> tuple:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def auth_url(name: str, client_id: str, redirect_uri: str, state: str, challenge: str) -> str:
    p = provider(name)
    query = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": p["scope"], "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256", **p["extra"]}
    return f"{p['auth']}?{urlencode(query)}"


_PAGE = ("<html><body style='background:#08080c;color:#ddd;font:16px sans-serif;display:grid;place-items:center;height:100vh;margin:0'>"
         "<p>%s</p></body></html>")


class LoopbackReceiver:
    """Listens on 127.0.0.1 (this computer only) on a free port for the one redirect that ends a sign-in."""

    def __init__(self, loopback_host: str = "localhost"):
        self._hits: list = []
        hits = self._hits

        class Handler(BaseHTTPRequestHandler):
            timeout = 5                                   # a client that connects and says nothing must not stall the sign-in

            def do_GET(self):  # noqa: N802
                parts = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(parts.query).items()}
                ok = parts.path == "/" and ("state" in q)
                self.send_response(200 if ok else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                if ok:
                    hits.append(q)
                    self.wfile.write((_PAGE % "Signed in. You can close this tab and go back to NOVA.").encode())

            def log_message(self, *args):
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._server.timeout = 0.25
        self.redirect_uri = f"http://{loopback_host}:{self._server.server_address[1]}"

    def wait(self, state: str, timeout: float = 180) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._server.handle_request()
            while self._hits:
                hit = self._hits.pop(0)
                if not hmac.compare_digest(hit.get("state", "").encode(), state.encode()):
                    continue                                   # not from the sign-in we started: ignore it
                if hit.get("error"):
                    raise MailError("Sign-in was cancelled or denied")
                if hit.get("code"):
                    return hit["code"]
        raise MailError("Sign-in did not finish in time. Try again.")

    def close(self) -> None:
        self._server.server_close()


class TokenStore:
    """Access/refresh tokens per provider, in the secret store."""

    def __init__(self, secret_store, now=time.time):
        self._s, self._now = secret_store, now

    @staticmethod
    def _key(name: str) -> str:
        return f"mail_{name}_token"

    def load(self, name: str):
        raw = self._s.get(self._key(name))
        try:
            t = json.loads(raw) if raw else None
        except ValueError:
            return None
        return t if isinstance(t, dict) and t.get("access") else None


    def save(self, name: str, response: dict, email=None) -> dict:
        old = self.load(name) or {}
        token = {"access": str(response["access_token"]), "refresh": str(response.get("refresh_token") or old.get("refresh") or ""),
                 "expires_at": self._now() + float(response.get("expires_in", 3600)), "email": email or old.get("email") or "", "v": SCOPE_VERSION}
        self._s.set(self._key(name), json.dumps(token))
        return token

    def expired(self, token: dict) -> bool:
        return self._now() >= float(token.get("expires_at", 0)) - EXPIRY_MARGIN

    def delete(self, name: str) -> None:
        self._s.delete(self._key(name))
