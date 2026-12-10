"""Mail (Gmail): "what's unread", "read my latest email from Sam", "reply to Sam saying Friday works", "send an email to…", "archive that", "trash the GitHub emails".

It uses the same handlers as the Mail page (mail.search, mail.thread, mail.reply, mail.send, mail.action, …). Anything that sends mail or deletes it is read back and confirmed
first; saving a draft and archiving (both undoable, nothing leaves the computer) are not. What an email says is somebody else's text: reading mail makes the agent ask
before it changes anything (see UNTRUSTED_SECTION_TOOLS)."""
import re
import time

from assistant.mail_safety import SendGuard, address_of, explain, skip_reason
from assistant.sections.base import SectionBase, SectionError, Target
from assistant.sections.match import count, join_names, snippet
from assistant.toolkit import ToolResult, _t

SAY_LATEST, MAX_LIST, MAX_BODY_SPOKEN, MAX_BODY_READ = 3, 8, 160, 1400
PIN_SECONDS = 300                                 # how long the email read back for a yes stays THE email that yes applies to
ADDRESS = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]{2,}$")
MARKS = {"read": "read", "unread": "unread", "star": "star", "unstar": "unstar"}
NOT_SIGNED_IN = "Mail isn't connected yet. Open the Mail section and sign in to Gmail first."


def _sender(row_or_text) -> str:
    """"Sam Rao <sam@acme.com>" -> "Sam Rao"; a bare address stays as it is."""
    text = row_or_text.get("from", "") if isinstance(row_or_text, dict) else str(row_or_text or "")
    name = re.sub(r"<[^>]*>", "", text).strip().strip('"')
    return name or text.strip() or "someone"


def _about(row: dict) -> str:
    return f"{_sender(row)} about {row.get('subject') or 'no subject'}"


class Mail(SectionBase):
    TOOLS = (
        _t("mail_summary", "how many unread emails the user has in Gmail, and who the latest unread ones are from", "read"),
        _t("search_mail", "search the user's Gmail (words, or Gmail syntax such as from:sam, is:unread, has:attachment) and list the best matches", "read", query=str),
        _t("read_email", "read one email in Gmail: the newest conversation matching query (empty = the latest in the inbox); gives its newest message", "read", query=(str, "")),
        _t("send_email", "send a new email from the user's Gmail to one address with a subject and a body", "confirm", to=str, subject=str, body=str),
        _t("reply_email", "reply to the newest conversation in Gmail matching query (empty = the latest in the inbox) with the given text", "confirm", body=str, query=(str, "")),
        _t("draft_email", "save an email as a draft in Gmail without sending it", "act", to=str, subject=str, body=(str, "")),
        _t("archive_email", "archive the newest conversation matching query (empty = the latest in the inbox): it leaves the inbox but stays in All Mail", "act", query=(str, "")),
        _t("trash_email", "move the newest conversation matching query (empty = the latest in the inbox) to the Gmail trash", "confirm", query=(str, "")),
        _t("mark_email", "mark the newest matching conversation: action is read, unread, star or unstar", "act", action=str, query=(str, "")),
    )
    ASK = {"send_email": "Send an email to {to} with the subject {subject}?", "reply_email": "Reply to {label}, saying: {body}?", "trash_email": "Move the email from {label} to the trash?"}

    def __init__(self, ctx):
        super().__init__(ctx)
        self._guard = SendGuard()                       # remembers what was sent today: never twice, never over the limits
        self._pinned: dict = {}                         # (tool, query) -> (thread id, when): the conversation that was read back, so a yes can't land on a newer one

    # ---- finding things
    def _own_email(self) -> str:
        return next((a.get("email", "") for a in self.api("mail.status") or [] if a.get("id") == "google"), "")

    def _provider(self) -> str:
        accounts = self.api("mail.status") or []
        connected = [a["id"] for a in accounts if a.get("connected")]
        if "google" in connected:
            return "google"
        raise SectionError(NOT_SIGNED_IN)

    def _threads(self, provider: str, query: str = "", inbox: bool = False) -> list:
        label = "INBOX" if inbox else "ALL"
        return (self.api("mail.search", {"provider": provider, "label": label, "query": query}) or {}).get("threads") or []

    def _find(self, query: str):
        provider = self._provider()
        query = (query or "").strip()
        rows = self._threads(provider, query, inbox=not query)
        return provider, (rows[0] if rows else None)

    def _last_message(self, provider: str, row: dict) -> dict:
        messages = (self.api("mail.thread", {"provider": provider, "id": row["id"]}) or {}).get("messages") or []
        return messages[-1] if messages else {}

    def _reply_check(self, provider: str, row: dict, body: str):
        """(address the reply goes to, problem or None). Judged on the LAST message's real sender and Reply-To, never on the list row's display names."""
        last = self._last_message(provider, row)
        own = self._own_email()
        unsub = last.get("unsubscribe") or {}
        headers = {"list-unsubscribe": "1"} if unsub.get("url") or unsub.get("mailto") else None
        address = address_of(last.get("replyTo") or last.get("from") or row.get("from", ""))
        for who in (last.get("from") or row.get("from", ""), address):
            reason = skip_reason(who, own, last.get("labels") or (), headers)
            if reason:
                return address, ToolResult(False, f"I won't reply, {explain(reason)}.")
        if not address:
            return address, ToolResult(False, "I couldn't tell who that email should be answered to.")
        blocked = self._guard.check(address, "Re: " + (row.get("subject") or ""), body)
        return address, (ToolResult(False, blocked + ".") if blocked else None)

    def _pin(self, tool: str, query: str, row: dict, consume: bool = False):
        """None when `row` is still the conversation that was read back for this request; otherwise the refusal to give (and the pin is dropped, so asking again works)."""
        key, now = (tool, (query or "").strip()), time.monotonic()
        self._pinned = {k: v for k, v in self._pinned.items() if now - v[1] < PIN_SECONDS}
        pinned = self._pinned.get(key)
        if pinned and pinned[0] != row["id"]:
            self._pinned.pop(key, None)
            return ToolResult(False, "A newer email arrived since I read that back, so I stopped. Ask me again.")
        if consume:
            self._pinned.pop(key, None)
        else:
            self._pinned.setdefault(key, (row["id"], now))
        return None

    def target(self, tool: str, args: dict) -> Target:
        if tool == "send_email":
            to = str(args.get("to", "")).strip()
            if not ADDRESS.match(to):
                return Target(problem=ToolResult(False, f"{to or 'That'} isn't an email address I can send to."))
            self._provider()
            blocked = self._guard.check(to, str(args.get("subject", "")), str(args.get("body", "")))
            return Target(label=to, problem=ToolResult(False, blocked + ".")) if blocked else Target(label=to)
        _, row = self._find(args.get("query", ""))
        if row is None:
            return Target(problem=ToolResult(False, f"I couldn't find an email matching {args.get('query') or 'the inbox'}."))
        changed = self._pin(tool, args.get("query", ""), row) if tool in ("reply_email", "trash_email") else None
        if changed:
            return Target(problem=changed)
        if tool == "reply_email":
            address, problem = self._reply_check(self._provider(), row, str(args.get("body", "")))
            if problem:
                return Target(problem=problem)
            return Target(label=f"{_sender(row)} <{address}> about {row.get('subject') or 'no subject'}", item=row)
        return Target(label=_sender(row) if tool == "trash_email" else _about(row), item=row)

    # ---- reading
    def mail_summary(self) -> ToolResult:
        provider = self._provider()
        unread = ((self.api("mail.unreadCounts", {"provider": provider, "ids": ["INBOX"]}) or {}).get("INBOX") or {}).get("unread", 0)
        latest = self._threads(provider, "is:unread", inbox=True)[:SAY_LATEST]
        if not unread and not latest:
            return ToolResult(True, "Your inbox has no unread mail.")
        names = join_names([_sender(r) for r in latest])
        spoken = f"You have {unread or len(latest)} unread in your inbox" + (f". The latest are from {names}." if latest else ".")
        rows = "; ".join(f"{_about(r)}: {snippet(r.get('snippet', ''), 60)}" for r in latest)
        return ToolResult(True, f"{spoken} {rows}".strip(), spoken)

    def search_mail(self, query: str) -> ToolResult:
        provider = self._provider()
        rows = self._threads(provider, query.strip())
        if not rows:
            return ToolResult(True, f"There is no email matching {query.strip()}.")
        spoken = f"I found {count(len(rows), 'conversation')}. The first is from {_about(rows[0])}."
        lines = "; ".join(f"{_about(r)}{' (unread)' if r.get('unread') else ''}: {snippet(r.get('snippet', ''), 60)}" for r in rows[:MAX_LIST])
        return ToolResult(True, f"{spoken} Results: {lines}.", spoken)

    def read_email(self, query: str = "") -> ToolResult:
        provider, row = self._find(query)
        if row is None:
            return ToolResult(False, f"I couldn't find an email matching {query.strip() or 'the inbox'}.")
        messages = (self.api("mail.thread", {"provider": provider, "id": row["id"]}) or {}).get("messages") or []
        if not messages:
            return ToolResult(False, "That conversation has no messages.")
        last = messages[-1]
        body = (last.get("body") or row.get("snippet") or "").strip()
        who, subject = _sender(last.get("from") or row), last.get("subject") or row.get("subject") or "no subject"
        return ToolResult(True, f"Email from {who}, subject {subject}: {snippet(body, MAX_BODY_READ)}", f"{who} wrote about {subject}: {snippet(body, MAX_BODY_SPOKEN)}")

    # ---- writing
    def send_email(self, to: str, subject: str, body: str) -> ToolResult:
        to, provider = to.strip(), self._provider()
        if not ADDRESS.match(to):
            return ToolResult(False, f"{to or 'That'} isn't an email address I can send to.")
        blocked = self._guard.check(to, subject, body)
        if blocked:
            return ToolResult(False, blocked + ".")
        self.api("mail.send", {"provider": provider, "draft": {"to": to, "subject": subject, "body": body}})
        self._guard.record(to, subject, body)
        return ToolResult(True, f"Sent to {to}.")

    def reply_email(self, body: str, query: str = "") -> ToolResult:
        provider, row = self._find(query)
        if row is None:
            return ToolResult(False, f"I couldn't find an email matching {query.strip() or 'the inbox'}.")
        changed = self._pin("reply_email", query, row, consume=True)
        if changed:
            return changed
        address, problem = self._reply_check(provider, row, body)
        if problem:
            return problem
        self.api("mail.reply", {"provider": provider, "id": row["ids"][-1], "body": body, "replyAll": False})
        self._guard.record(address, "Re: " + (row.get("subject") or ""), body)
        return ToolResult(True, f"Replied to {_sender(row)} <{address}>.")

    def draft_email(self, to: str, subject: str, body: str = "") -> ToolResult:
        self.api("mail.draftSave", {"provider": self._provider(), "draft": {"to": to.strip(), "subject": subject, "body": body}})
        return ToolResult(True, "Saved as a draft in Gmail. Nothing was sent.")

    # ---- organising
    def _act(self, action: str, query: str, done: str) -> ToolResult:
        provider, row = self._find(query)
        if row is None:
            return ToolResult(False, f"I couldn't find an email matching {query.strip() or 'the inbox'}.")
        if action == "trash":
            changed = self._pin("trash_email", query, row, consume=True)
            if changed:
                return changed
        self.api("mail.action", {"provider": provider, "action": action, "ids": list(row["ids"])})
        return ToolResult(True, done.format(who=_sender(row)))

    def archive_email(self, query: str = "") -> ToolResult:
        return self._act("archive", query, "Archived the email from {who}.")

    def trash_email(self, query: str = "") -> ToolResult:
        return self._act("trash", query, "Moved the email from {who} to the trash.")

    def mark_email(self, action: str, query: str = "") -> ToolResult:
        wanted = MARKS.get(action.strip().lower())
        if wanted is None:
            return ToolResult(False, "I can mark an email read, unread, starred or unstarred.")
        return self._act(wanted, query, "Marked the email from {who} as " + wanted + ".")
