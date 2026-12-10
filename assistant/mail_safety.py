"""Send-safety rules for the assistant's mail, ported from SendSafe (packages/rules/src/safety.ts): never reply to yourself, bounces, no-reply senders
or mailing lists, never send the same mail twice, never go over a daily limit. Pure Python, no I/O: the Mail section owns one SendGuard."""
import hashlib
import re
import threading
import time
from collections import deque

SENDS_PER_RECIPIENT_PER_DAY = 5
SENDS_PER_DAY = 50
DUPLICATE_WINDOW_S = 600
DAY_S = 86_400

_NO_REPLY = re.compile(r"^(no[-_.]?reply|do[-_.]?not[-_.]?reply|notifications?|alerts?|bounces?)([-_.+].*)?$")
_BOUNCE = re.compile(r"^(mailer[-_.]?daemon|postmaster)$")
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
REASONS = {
    "sent_by_self": "that email is from you",
    "spam_or_trash": "that email is in spam or the trash",
    "bounce": "that is a bounce message, nobody reads replies to it",
    "no_reply_sender": "that sender doesn't read replies (a no-reply address)",
    "mailing_list": "that is a newsletter or mailing list",
    "auto_submitted": "that is an automatic message",
}


def address_of(header: str) -> str:
    """"Sam Rao <Sam@Acme.com>" -> "sam@acme.com"; "" when there is no address."""
    m = _ADDRESS.search(header or "")
    return m.group().lower() if m else ""


def _local(email: str) -> str:
    return email.split("@", 1)[0].lower()


def skip_reason(sender: str, own_email: str = "", labels=(), headers=None) -> str:
    """Why Nova must not reply to this message ("" when it is fair game). `sender` is a From header; `headers` is an optional {lowercase name: value} map."""
    email = address_of(sender)
    labels = set(labels or ())
    if email and email == (own_email or "").lower() or labels & {"SENT", "DRAFT"}:
        return "sent_by_self"
    if labels & {"SPAM", "TRASH"}:
        return "spam_or_trash"
    if _BOUNCE.match(_local(email)):
        return "bounce"
    h = {k.lower(): str(v).strip().lower() for k, v in (headers or {}).items()}
    if h.get("auto-submitted", "no") not in ("", "no"):
        return "auto_submitted"
    if h.get("precedence") in ("bulk", "junk", "list", "auto_reply") or "list-unsubscribe" in h or "list-id" in h:
        return "mailing_list"
    if _NO_REPLY.match(_local(email)):
        return "no_reply_sender"
    return ""


def explain(reason: str) -> str:
    return REASONS.get(reason, reason)


class SendGuard:
    """Remembers what was sent in the last day and refuses a repeat, or too many. check() before sending, record() after it worked."""

    def __init__(self, clock=time.time, per_recipient=SENDS_PER_RECIPIENT_PER_DAY, per_day=SENDS_PER_DAY, window=DUPLICATE_WINDOW_S):
        self._clock, self._per_recipient, self._per_day, self._window = clock, per_recipient, per_day, window
        self._sent: deque = deque()                       # (time, recipient, fingerprint)
        self._lock = threading.Lock()

    @staticmethod
    def _fingerprint(subject: str, body: str) -> str:
        return hashlib.sha256(f"{subject.strip()}\n{body.strip()}".encode()).hexdigest()

    def _recent(self) -> list:
        cutoff = self._clock() - DAY_S
        while self._sent and self._sent[0][0] < cutoff:
            self._sent.popleft()
        return list(self._sent)

    def check(self, to: str, subject: str, body: str) -> str:
        """"" when sending is fine, otherwise a short plain reason."""
        now, to, fp = self._clock(), to.strip().lower(), self._fingerprint(subject, body)
        with self._lock:
            recent = self._recent()
        if any(r == to and f == fp and now - t < self._window for t, r, f in recent):
            return f"I already sent exactly that to {to} a moment ago"
        if sum(1 for _, r, _f in recent if r == to) >= self._per_recipient:
            return f"I've already sent {to} {self._per_recipient} emails today"
        if len(recent) >= self._per_day:
            return f"I've reached today's limit of {self._per_day} emails"
        return ""

    def record(self, to: str, subject: str, body: str) -> None:
        with self._lock:
            self._sent.append((self._clock(), to.strip().lower(), self._fingerprint(subject, body)))
