"""Shared fakes for the mail tests: an in-memory settings/secret store and a routable fake HTTP layer (no network, no real credentials)."""
import base64
import json

from core.mail import MailService


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k, "")
    def set(self, k, v): self.d[k] = v
    def delete(self, k): self.d.pop(k, None)


class FakeHttp:
    """Routes (method, url-prefix) -> (status, body | callable | list of bodies used in turn); the longest matching prefix wins; records calls."""
    def __init__(self): self.routes, self.calls = [], []
    def on(self, method, prefix, status=200, body=None):
        self.routes.append((method, prefix, status, {} if body is None else body))
    def __call__(self, method, url, headers=None, form=None, body=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "form": form, "body": body})
        best = None
        for r in self.routes:
            if r[0] == method and url.startswith(r[1]) and (best is None or len(r[1]) >= len(best[1])):
                best = r
        if best is None:
            raise AssertionError(f"unexpected {method} {url}")
        _, _, status, resp = best
        if callable(resp):
            resp = resp(self.calls[-1])
        elif isinstance(resp, list):
            resp = resp.pop(0) if len(resp) > 1 else resp[0]
        return status, resp
    def sent(self, method, fragment):
        return [c for c in self.calls if c["method"] == method and fragment in c["url"]]


def b64(data) -> str:
    return base64.urlsafe_b64encode(data if isinstance(data, bytes) else data.encode()).decode()


def make_service(tmp_path=None, provider="google"):
    settings, secrets, http, sleeps, opened = Mem(), Mem(), FakeHttp(), [], []
    svc = MailService(settings, secrets, http=http, open_url=lambda u: None, now=lambda: 1000.0, sleep=sleeps.append, downloads=tmp_path,
                      open_link=opened.append, open_path=opened.append)
    svc.configure(provider, "client-id", "client-secret" if provider == "google" else "")
    secrets.set(f"mail_{provider}_token", json.dumps({"access": "tok", "refresh": "ref", "expires_at": 9999.0, "email": "me@example.com", "v": 3}))
    return svc, http, sleeps, opened, settings


def meta_msg(mid, thread, labels, ms, subject="Hi", frm="Ann <ann@x.com>", snippet="snip"):
    return {"id": mid, "threadId": thread, "labelIds": labels, "internalDate": str(ms), "snippet": snippet,
            "payload": {"headers": [{"name": "From", "value": frm}, {"name": "Subject", "value": subject}, {"name": "To", "value": "me@example.com"}]}}
