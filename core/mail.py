"""NOVA's Mail: read, search, write and delete e-mail in Gmail and Outlook through their official APIs (Gmail API, Microsoft Graph),
so mail opens inside NOVA instead of in a browser window laid over it.

Gmail is the full client (labels, conversations, drafts, attachments, safe HTML: see mail_gmail / mail_compose / mail_html); Outlook keeps the basics.
Nothing here runs in the background: every call does its work and returns. The network, the browser launch, the clock and sleep are injected for tests."""
import html
import json
import os
import re
import secrets as _rand
import subprocess
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from core.mail_compose import ComposeOps
from core.mail_gmail import GMAIL, GmailOps, check_id as _check_id, gmail_body, header as _header, iso as _iso, strip_html  # noqa: F401 - re-exported
from core.mail_oauth import LoopbackReceiver, MailError, PROVIDERS, SCOPE_VERSION, TokenStore, auth_url, pkce_pair, provider
from core.webapps import valid_email

PAGE_SIZE = 25
GRAPH = "https://graph.microsoft.com/v1.0"
HOSTS = {"oauth2.googleapis.com", "gmail.googleapis.com", "www.googleapis.com", "docs.googleapis.com", "sheets.googleapis.com", "people.googleapis.com",
         "tasks.googleapis.com", "login.microsoftonline.com", "graph.microsoft.com"}
MAX_SIGNATURE = 2000
CAP_JSON, CAP_ATTACHMENT = 5_000_000, 40_000_000      # an attachment arrives base64-wrapped in JSON: 25 MB of file is ~34 MB of text
BACKOFF, MAX_RETRIES = 1.0, 3
RATE_REASONS = ("ratelimitexceeded", "userratelimitexceeded", "quotaexceeded")
_PICK = "id,subject,bodyPreview,isRead,receivedDateTime,from"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx is an error here: following it would re-send the access token (or the client secret) to wherever the answer points."""

    def redirect_request(self, *args, **kwargs):
        return None


def default_http(method: str, url: str, headers=None, form=None, body=None) -> tuple:
    """(status, parsed JSON or {}). Only ever talks https to the Google and Microsoft API hosts."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise MailError("That address is not allowed")
    data, hdrs = None, dict(headers or {})
    if form is not None:
        data, hdrs["Content-Type"] = urlencode(form).encode(), "application/x-www-form-urlencoded"
    elif isinstance(body, bytes):
        data = body                                                                  # an upload: the caller set Content-Type
    elif body is not None:
        data, hdrs["Content-Type"] = body.encode(), "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as r:       # noqa: S310 - https + allow-listed hosts only, never redirected
            status, raw = r.status, r.read(CAP_ATTACHMENT if "/attachments/" in url else CAP_JSON)
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read(200_000)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise MailError("Couldn't reach the mail server. Check your internet connection.") from None
    try:
        return status, (json.loads(raw) if raw else {})
    except ValueError:
        return status, {}


def _person(addr: dict) -> str:
    a = (addr or {}).get("emailAddress") or {}
    return f"{a['name']} <{a['address']}>" if a.get("name") and a.get("address") else a.get("address", "")


def _xdg_open(path: str) -> None:
    subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)   # noqa: S603,S607 - a fixed program and one path


def _as_ids(value) -> list:
    return [value] if isinstance(value, str) else list(value or [])


def _explain(who: str, status: int, resp) -> str:
    """A user-facing sentence for a failed API call: never a status code, never a stack trace."""
    err = resp.get("error") if isinstance(resp, dict) else None
    msg = str((err.get("message") if isinstance(err, dict) else err) or "")
    low = msg.lower()
    if status == 403 and ("has not been used" in low or "is disabled" in low or "accessnotconfigured" in low):
        return f"The {who} API isn't enabled for your Google project. Enable it in Google Cloud, then try again."
    if status in (401, 403) and ("insufficient" in low or "scope" in low):
        return f"NOVA doesn't have permission for that yet. Sign out and sign in to {who} again to grant it."
    return {400: "That request wasn't accepted. Check what you entered and try again.", 401: f"Sign in to {who} again.",
            403: f"{who} refused that. You may not have permission, or the access NOVA was given doesn't cover it.",
            404: "That message or label no longer exists.", 409: "That already exists.", 413: "That is too large to send.",
            429: f"{who} is busy right now. Try again in a moment."}.get(status) or (f"{who} is having trouble. Try again shortly." if status >= 500 else f"{who} couldn't do that.")


class MailService:
    def __init__(self, settings, secret_store, http=None, open_url=None, now=time.time, receiver=LoopbackReceiver, sleep=time.sleep,
                 open_link=None, open_path=None, downloads=None):
        self._settings, self._secrets, self._http = settings, secret_store, http or default_http
        self._open = open_url or (lambda url: None)
        self._open_web = open_link or self._open
        self._open_file = open_path or _xdg_open
        self._downloads = Path(downloads) if downloads else Path.home() / "Downloads"
        self._now, self._receiver, self._sleep = now, receiver, sleep
        self._tokens = TokenStore(secret_store, now=now)
        self._lock = threading.Lock()
        self._saved: set = set()                       # paths saved this session: the only files "open" will launch
        self._gmail = GmailOps(self)
        self._compose = ComposeOps(self, self._gmail)

    # ---- setup + status
    def _client(self, name: str) -> tuple:
        return self._settings.get(f"mail_{name}_client_id") or "", self._secrets.get(f"mail_{name}_client_secret") or ""

    def _status(self, name: str) -> dict:
        cid, _ = self._client(name)
        token = self._tokens.load(name)
        return {"id": name, "name": PROVIDERS[name]["name"], "configured": bool(cid), "connected": bool(token), "email": (token or {}).get("email", ""),
                "needsSecret": PROVIDERS[name]["needs_secret"],
                "needsReconnect": bool(token) and token.get("v") != SCOPE_VERSION}

    def status(self) -> list:
        return [self._status(n) for n in PROVIDERS]

    def configure(self, name: str, client_id: str, client_secret: str = "") -> dict:
        p = provider(name)
        client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
        if not client_id or len(client_id) > 300 or not client_id.isprintable() or " " in client_id:
            raise MailError("Paste the client ID from your app registration")
        if p["needs_secret"] and (not client_secret or len(client_secret) > 300):
            raise MailError("Paste the client secret as well (Google needs both)")
        self._settings.set(f"mail_{name}_client_id", client_id)
        self._secrets.set(f"mail_{name}_client_secret", client_secret) if client_secret else self._secrets.delete(f"mail_{name}_client_secret")
        return self._status(name)

    def disconnect(self, name: str) -> dict:
        provider(name)
        self._tokens.delete(name)
        return self._status(name)

    # ---- sign-in
    def _form(self, name: str, extra: dict) -> dict:
        cid, secret = self._client(name)
        form = {"client_id": cid, **extra}
        if secret:
            form["client_secret"] = secret
        return form

    def _token_call(self, name: str, form: dict) -> dict:
        status, body = self._http("POST", provider(name)["token"], form=form)
        if status != 200 or "access_token" not in body:
            raise MailError("The sign-in was refused" + (f": {body.get('error_description') or body.get('error')}" if isinstance(body, dict) and body.get("error") else ""))
        return body

    def connect(self, name: str) -> dict:
        provider(name)
        cid, _ = self._client(name)
        if not cid:
            raise MailError(f"Add your {PROVIDERS[name]['name']} client ID first (Set up)")
        verifier, challenge = pkce_pair()
        state = _rand.token_urlsafe(24)
        rx = self._receiver("127.0.0.1" if name == "google" else "localhost")
        try:
            self._open(auth_url(name, cid, rx.redirect_uri, state, challenge))
            code = rx.wait(state)
        finally:
            rx.close()
        body = self._token_call(name, self._form(name, {"grant_type": "authorization_code", "code": code, "redirect_uri": rx.redirect_uri, "code_verifier": verifier}))
        self._tokens.save(name, body)
        try:
            if name == "google":
                email = self._call(name, "GET", f"{GMAIL}/profile").get("emailAddress", "")
            else:
                me = self._call(name, "GET", f"{GRAPH}/me?$select=mail,userPrincipalName")
                email = me.get("mail") or me.get("userPrincipalName") or ""
        except MailError:
            email = ""
        self._tokens.save(name, body, email=email)
        return self._status(name)

    def _refresh(self, name: str, token: dict) -> dict:
        """Exchange the refresh token. Under a lock, and only if nobody refreshed since `token` was read (parallel fetches share one refresh)."""
        with self._lock:
            current = self._tokens.load(name)
            if current and current.get("access") != token.get("access"):
                return current
            if not token.get("refresh"):
                self._tokens.delete(name)
                raise MailError(f"Sign in to {PROVIDERS[name]['name']} again")
            try:
                body = self._token_call(name, self._form(name, {"grant_type": "refresh_token", "refresh_token": token["refresh"]}))
            except MailError:
                self._tokens.delete(name)
                raise MailError(f"Sign in to {PROVIDERS[name]['name']} again") from None
            return self._tokens.save(name, body)

    # ---- API plumbing
    def _fresh(self, name: str) -> dict:
        token = self._tokens.load(name)
        if not token:
            raise MailError(f"Sign in to {PROVIDERS[name]['name']} first")
        return self._refresh(name, token) if self._tokens.expired(token) else token

    @staticmethod
    def _rate_limited(status: int, resp) -> bool:
        err = resp.get("error") if isinstance(resp, dict) else None
        reasons = " ".join(str(e.get("reason", "")) for e in (err.get("errors") or []) if isinstance(e, dict)).lower() if isinstance(err, dict) else ""
        return status == 429 or (status == 403 and any(r in reasons for r in RATE_REASONS))

    def _call(self, name: str, method: str, url: str, body=None, headers=None, raw=None, idempotent=None) -> dict:
        """One authorised API call. Refreshes an expired or rejected token once; retries rate limits (and, for calls that are safe to repeat, server
        hiccups) with exponential backoff; turns every failure into a message that is fit to show."""
        token, refreshed, attempt = self._fresh(name), False, 0
        safe_retry = method != "POST" if idempotent is None else idempotent
        while True:
            payload = raw if raw is not None else (None if body is None else json.dumps(body))
            status, resp = self._http(method, url, headers={"Authorization": f"Bearer {token['access']}", **(headers or {})}, body=payload)
            if status == 401 and not refreshed:
                token, refreshed = self._refresh(name, token), True
                continue
            if attempt < MAX_RETRIES and (self._rate_limited(status, resp) or (status in (500, 502, 503, 504) and safe_retry)):
                self._sleep(BACKOFF * 2 ** attempt)
                attempt += 1
                continue
            break
        if status >= 400:
            raise MailError(_explain(PROVIDERS[name]["name"], status, resp))
        return resp if isinstance(resp, dict) else {}

    def pmap(self, fn, items) -> list:
        """fn over items on a few short-lived threads (the pool is gone when this returns). The token is refreshed once up front."""
        items = list(items)
        if not items:
            return []
        self._fresh("google")
        with ThreadPoolExecutor(max_workers=6) as pool:
            return list(pool.map(fn, items))

    def email(self, name: str) -> str:
        return (self._tokens.load(name) or {}).get("email", "")

    def request(self, name: str, method: str, url: str, body=None, headers=None) -> dict:
        """An authorised call to the provider's API (calendar, tasks, files…); refreshes the token and turns errors into friendly messages."""
        provider(name)
        return self._call(name, method, url, body, headers)

    def token(self, name: str) -> str:
        t = self._tokens.load(provider(name) and name)
        if not t:
            raise MailError(f"Sign in to {PROVIDERS[name]['name']} first")
        return (self._refresh(name, t) if self._tokens.expired(t) else t)["access"]

    # ---- mail
    def list(self, name: str, query: str = "", page: str = "") -> dict:
        provider(name)
        query = " ".join(str(query or "").split())[:300]
        if name == "google":
            params = {"maxResults": PAGE_SIZE, "labelIds": "INBOX"}
            if query:
                params["q"] = query
            if page:
                params["pageToken"] = str(page)[:500]
            ids = self._call(name, "GET", f"{GMAIL}/messages?{urlencode(params)}")
            meta = "format=metadata&metadataHeaders=From&metadataHeaders=Subject"
            with ThreadPoolExecutor(max_workers=8) as pool:
                rows = list(pool.map(lambda m: self._call(name, "GET", f"{GMAIL}/messages/{_check_id(m['id'])}?{meta}"), ids.get("messages", [])))
            return {"messages": [self._gmail_item(r) for r in rows], "next": ids.get("nextPageToken", "")}
        if page:
            if not page.startswith(GRAPH + "/"):
                raise MailError("That page isn't valid")
            url = page
        else:
            params = {"$top": PAGE_SIZE, "$select": _PICK}
            if query:
                params["$search"] = '"' + query.replace('"', " ") + '"'
            else:
                params["$orderby"] = "receivedDateTime desc"
            url = f"{GRAPH}/me/mailFolders/inbox/messages?{urlencode(params, quote_via=quote)}"
        data = self._call(name, "GET", url)
        return {"messages": [self._graph_item(r) for r in data.get("value", [])], "next": data.get("@odata.nextLink", "")}

    @staticmethod
    def _gmail_item(r: dict) -> dict:
        payload = r.get("payload") or {}
        return {"id": r.get("id", ""), "from": _header(payload, "From"), "subject": _header(payload, "Subject") or "(no subject)",
                "snippet": html.unescape(r.get("snippet", "")), "date": _iso(r.get("internalDate")), "unread": "UNREAD" in r.get("labelIds", [])}

    @staticmethod
    def _graph_item(r: dict) -> dict:
        return {"id": r.get("id", ""), "from": _person(r.get("from")), "subject": r.get("subject") or "(no subject)", "snippet": r.get("bodyPreview", ""),
                "date": r.get("receivedDateTime", ""), "unread": not r.get("isRead", True)}

    def get(self, name: str, message_id: str, images: bool = False) -> dict:
        """One message. Gmail: the full dict (headers, text, sanitised html, attachments, unsubscribe); `images` loads remote images. 'body' is the plain text."""
        provider(name)
        mid = _check_id(message_id)
        if name == "google":
            m = self._gmail.message(mid, images)
            return {**m, "body": m["text"]}
        r = self._call(name, "GET", f"{GRAPH}/me/messages/{quote(mid)}?$select={_PICK},body,toRecipients", headers={"Prefer": 'outlook.body-content-type="text"'})
        return {**self._graph_item(r), "to": ", ".join(_person(t) for t in r.get("toRecipients", [])), "body": ((r.get("body") or {}).get("content") or "").strip()}

    def mark_read(self, name: str, message_id, read: bool = True) -> None:
        """Mark one message (or a list of ids) read, or unread with read=False."""
        provider(name)
        if name == "google":
            self._gmail.modify(_as_ids(message_id), [] if read else ["UNREAD"], ["UNREAD"] if read else [])
        else:
            for mid in _as_ids(message_id):
                self._call(name, "PATCH", f"{GRAPH}/me/messages/{quote(_check_id(mid))}", {"isRead": read})

    def trash(self, name: str, message_id) -> None:
        """Move one message (or a list of ids) to the trash."""
        provider(name)
        if name == "google":
            self._gmail.trash(_as_ids(message_id))
        else:
            for mid in _as_ids(message_id):
                self._call(name, "POST", f"{GRAPH}/me/messages/{quote(_check_id(mid))}/move", {"destinationId": "deleteditems"})

    def send(self, name: str, to: str, subject: str, body: str) -> None:
        provider(name)
        to, subject, body = (to or "").strip(), (subject or "").strip(), str(body or "")[:100_000]
        if not valid_email(to):
            raise MailError("That e-mail address doesn't look right")
        if "\n" in subject or "\r" in subject or len(subject) > 300:
            raise MailError("The subject must be one short line")
        if name == "google":
            self._compose.send_message({"to": to, "subject": subject, "body": body})
        else:
            self._call(name, "POST", f"{GRAPH}/me/sendMail", {"message": {"subject": subject, "body": {"contentType": "Text", "content": body},
                                                                             "toRecipients": [{"emailAddress": {"address": to}}]}, "saveToSentItems": True})

    # ---- Gmail client (Outlook keeps list / read / send / trash only)
    def _google(self, name: str) -> GmailOps:
        provider(name)
        if name != "google":
            raise MailError("That isn't available for Outlook yet.")
        return self._gmail

    def labels(self, name: str) -> list:
        """Folders, categories and the user's labels: [{id, name, kind: folder|category|label, color}]."""
        return self._google(name).labels()

    def unread_counts(self, name: str, ids=None) -> dict:
        """{label id: {unread, total}} in conversations, for the given label ids (default: all)."""
        return self._google(name).unread_counts(ids)

    def create_label(self, name: str, label_name: str) -> dict:
        return self._google(name).create_label(label_name)

    def rename_label(self, name: str, label_id: str, label_name: str) -> dict:
        return self._google(name).rename_label(label_id, label_name)

    def delete_label(self, name: str, label_id: str) -> None:
        self._google(name).delete_label(label_id)

    def search(self, name: str, label: str = "INBOX", query: str = "", page: str = "") -> dict:
        """One page of conversations {threads: [row], next, estimate}. A row has id, count, from, subject, snippet, date, unread, starred, important,
        labels and ids (its message ids). `query` is Gmail search syntax; label '' or 'ALL' searches all mail. Drafts: use drafts()."""
        if provider(name) and name == "google":
            return self._gmail.search(label, query, page)
        if label not in ("", "ALL", "INBOX"):
            raise MailError("That folder isn't available for Outlook yet.")
        out = self.list(name, query, page)
        rows = [{**m, "threadId": m["id"], "count": 1, "from": m["from"], "starred": False, "important": False, "labels": [], "ids": [m["id"]]} for m in out["messages"]]
        return {"threads": rows, "next": out["next"], "estimate": 0}

    def thread(self, name: str, thread_id: str, images: bool = False) -> dict:
        """A conversation {id, subject, messages: [get() dicts, oldest first]}."""
        return self._google(name).thread(thread_id, images)

    def modify(self, name: str, ids, add=(), remove=()) -> None:
        """Add / remove label ids on message ids (the basis of every action below)."""
        self._google(name).modify(_as_ids(ids), list(add), list(remove))

    def mark_unread(self, name: str, ids) -> None:
        self.mark_read(name, ids, read=False)

    def star(self, name: str, ids, on: bool = True) -> None:
        self.modify(name, ids, ["STARRED"] if on else [], [] if on else ["STARRED"])

    def unstar(self, name: str, ids) -> None:
        self.star(name, ids, on=False)

    def mark_important(self, name: str, ids, on: bool = True) -> None:
        self.modify(name, ids, ["IMPORTANT"] if on else [], [] if on else ["IMPORTANT"])

    def archive(self, name: str, ids) -> None:
        """Remove from the inbox (the mail stays in All Mail)."""
        self.modify(name, ids, [], ["INBOX"])

    def move_to_inbox(self, name: str, ids) -> None:
        self.modify(name, ids, ["INBOX"], [])

    def report_spam(self, name: str, ids) -> None:
        self.modify(name, ids, ["SPAM"], ["INBOX"])

    def not_spam(self, name: str, ids) -> None:
        self.modify(name, ids, ["INBOX"], ["SPAM"])

    def untrash(self, name: str, ids) -> None:
        self._google(name).trash(_as_ids(ids), undo=True)

    def delete_forever(self, name: str, ids) -> None:
        """Permanently delete messages (they should be in the trash). Needs Gmail's full-access permission, which NOVA doesn't request: you get a clear message."""
        self._google(name).delete_forever(_as_ids(ids))

    def add_label(self, name: str, ids, label_id: str) -> None:
        self.modify(name, ids, [label_id], [])

    def remove_label(self, name: str, ids, label_id: str) -> None:
        self.modify(name, ids, [], [label_id])

    # ---- compose
    def compose_context(self, name: str, message_id: str, mode: str) -> dict:
        """Pre-filled draft fields for mode 'reply' | 'reply_all' | 'forward' (quoted original, threading ids, attachments to carry)."""
        self._google(name)
        return self._compose.compose_context(message_id, mode)

    def send_message(self, name: str, draft: dict) -> dict:
        """Send a draft dict (to, cc, bcc, subject, body, html, threadId, inReplyTo, references, attachments [{path}], keep [...], draftId) -> {id, threadId}."""
        self._google(name)
        return self._compose.send_message(draft if isinstance(draft, dict) else {})

    def reply(self, name: str, message_id: str, body: str, reply_all: bool = False, attachments=None) -> dict:
        """Reply (or reply all) to a message with plain text `body`; threading is set for you."""
        self._google(name)
        d = self._compose.compose_context(message_id, "reply_all" if reply_all else "reply")
        return self._compose.send_message({**d, "body": str(body or "") + d["body"], "attachments": [{"path": p} for p in attachments or []]})

    def forward(self, name: str, message_id: str, to: str, body: str = "") -> dict:
        """Forward a message (with its attachments) to `to`."""
        self._google(name)
        d = self._compose.compose_context(message_id, "forward")
        return self._compose.send_message({**d, "to": to, "body": str(body or "") + d["body"]})

    def save_draft(self, name: str, draft: dict) -> dict:
        """Create or update (draftId) a draft -> {draftId, id, threadId}. Half-typed recipients are tolerated."""
        self._google(name)
        return self._compose.save_draft(draft if isinstance(draft, dict) else {})

    def drafts(self, name: str, page: str = "") -> dict:
        self._google(name)
        return self._compose.drafts(page)

    def get_draft(self, name: str, draft_id: str) -> dict:
        self._google(name)
        return self._compose.get_draft(draft_id)

    def delete_draft(self, name: str, draft_id: str) -> None:
        self._google(name)
        self._compose.delete_draft(draft_id)

    def signature(self) -> str:
        return str(self._settings.get("mail_signature") or "")

    def set_signature(self, text: str) -> str:
        text = str(text or "").replace("\r\n", "\n").strip()[:MAX_SIGNATURE]
        self._settings.set("mail_signature", text)
        return text

    # ---- attachments, links
    def save_attachment(self, name: str, message_id: str, attachment_id: str, filename: str, folder: str = "", part_id: str = "") -> dict:
        """Save an attachment (default folder ~/Downloads) under a safe, never-overwriting name -> {path, name, size}."""
        self._google(name)
        target = Path(folder).expanduser() if folder else self._downloads
        if folder and not target.is_dir():
            raise MailError("Choose a folder that exists")
        saved = self._compose.save_attachment(message_id, attachment_id, filename, str(target), part_id)
        self._saved.add(saved["path"])
        return saved

    def open_saved(self, path: str) -> None:
        """Open a file this session saved (nothing else can be launched through here)."""
        if path not in self._saved or not os.path.isfile(path):
            raise MailError("That file isn't available to open")
        self._open_file(path)

    def open_link(self, url: str) -> None:
        """Open a link from a message in the user's real browser (http / https only)."""
        url = str(url or "")
        if not re.match(r"https?://[^\s\x00-\x1f]{1,4000}\Z", url, re.I):
            raise MailError("That link can't be opened")
        self._open_web(url)
