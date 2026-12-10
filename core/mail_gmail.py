"""Gmail reading: parsing of Gmail API payloads into plain dicts, and the read / label / modify operations (GmailOps).

List rows come from metadata-only fetches (a fixed header list); full messages exist only for the duration of one call and are never cached."""
import base64
import codecs
import html
import re
from datetime import datetime, timezone
from email.header import decode_header, make_header
from html.parser import HTMLParser
from urllib.parse import urlencode

from core.mail_html import sanitize
from core.mail_mime import unsubscribe_links
from core.mail_oauth import MailError

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
PAGE_SIZE = 25
LIST_HEADERS = ("From", "To", "Cc", "Subject", "Date")
MAX_BATCH = 1000
MAX_TEXT = 500_000
INLINE_IMG_MAX, INLINE_TOTAL_MAX, INLINE_COUNT_MAX = 1_000_000, 4_000_000, 20
INLINE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
FOLDERS = (("INBOX", "Inbox"), ("STARRED", "Starred"), ("IMPORTANT", "Important"), ("SENT", "Sent"), ("DRAFT", "Drafts"), ("SPAM", "Spam"),
           ("TRASH", "Trash"), ("ALL", "All Mail"))
CATEGORIES = (("CATEGORY_PERSONAL", "Primary"), ("CATEGORY_SOCIAL", "Social"), ("CATEGORY_PROMOTIONS", "Promotions"), ("CATEGORY_UPDATES", "Updates"),
              ("CATEGORY_FORUMS", "Forums"))
SYSTEM_IDS = {i for i, _ in FOLDERS} | {i for i, _ in CATEGORIES} | {"UNREAD", "CHAT", "CATEGORY_PERSONAL"}
_ID = re.compile(r"[A-Za-z0-9_=\-]{1,200}\Z")
_LONG_ID = re.compile(r"[A-Za-z0-9_=.\-]{1,2000}\Z")
_LABEL_ID = re.compile(r"[A-Za-z0-9_\-]{1,100}\Z")
_PAGE = re.compile(r"[A-Za-z0-9_=.%+\-]{1,800}\Z")


# ---- validation
def check_id(value) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise MailError("That message isn't valid")
    return value


def check_long_id(value) -> str:
    if not isinstance(value, str) or not _LONG_ID.match(value):
        raise MailError("That attachment isn't valid")
    return value


def check_ids(values, limit: int = MAX_BATCH) -> list:
    if not isinstance(values, list) or not values or len(values) > limit:
        raise MailError("Select at least one message")
    return [check_id(v) for v in values]


def check_label(value) -> str:
    if not isinstance(value, str) or not _LABEL_ID.match(value):
        raise MailError("That label isn't valid")
    return value


def check_page(value) -> str:
    value = str(value or "")
    if value and not _PAGE.match(value):
        raise MailError("That page isn't valid")
    return value


def clean_query(value) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).split())[:500]


def clean_label_name(value) -> str:
    name = " ".join(str(value or "").split())
    if not name or len(name) > 100 or not name.isprintable() or name.upper() in SYSTEM_IDS:
        raise MailError("Give the label a name (up to 100 characters)")
    return name


# ---- plain text from HTML
class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def strip_html(text: str) -> str:
    p = _Text()
    p.feed(text)
    p.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(p.out)).strip()


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def gmail_body(payload: dict) -> str:
    """The readable text of a Gmail message: its text/plain part, or its HTML part with the tags removed."""
    found = {}

    def walk(part):
        mime, data = part.get("mimeType", ""), (part.get("body") or {}).get("data")
        if data and mime in ("text/plain", "text/html"):
            found.setdefault(mime, _decode(data))
        for child in part.get("parts") or []:
            walk(child)

    walk(payload or {})
    if "text/plain" in found:
        return found["text/plain"].strip()
    return strip_html(found["text/html"]) if "text/html" in found else ""


# ---- payload parsing
def header(payload: dict, name: str) -> str:
    return next((h.get("value", "") for h in (payload or {}).get("headers", []) if h.get("name", "").lower() == name.lower()), "")


def human(value: str) -> str:
    """A header value with RFC 2047 encoded words decoded (a no-op for text that is already decoded)."""
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:  # noqa: BLE001
        return value or ""


def iso(ms) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError, OverflowError, OSError):
        return ""


def b64bytes(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _charset(part: dict) -> str:
    m = re.search(r'charset="?([\w\-]+)', header(part, "Content-Type"), re.I)
    try:
        return codecs.lookup(m.group(1)).name if m else "utf-8"
    except LookupError:
        return "utf-8"


def part_text(part: dict) -> str:
    return b64bytes((part.get("body") or {}).get("data", "")).decode(_charset(part), "replace")


def walk(part: dict):
    yield part
    for child in part.get("parts") or []:
        yield from walk(child)


def bodies(payload: dict) -> tuple:
    """(text, html) of a message: the first text/plain and first text/html part that are not attachments."""
    text = markup = None
    for p in walk(payload or {}):
        if p.get("filename") or not (p.get("body") or {}).get("data"):
            continue
        if p.get("mimeType") == "text/plain" and text is None:
            text = part_text(p)
        elif p.get("mimeType") == "text/html" and markup is None:
            markup = part_text(p)
    return text, markup


def attachments_of(payload: dict) -> list:
    out = []
    for p in walk(payload or {}):
        body = p.get("body") or {}
        if not p.get("filename") or not (body.get("attachmentId") or body.get("data") is not None):
            continue
        cid = header(p, "Content-ID").strip().strip("<>")
        out.append({"id": body.get("attachmentId", ""), "partId": p.get("partId", ""), "filename": p["filename"], "mimeType": p.get("mimeType", ""),
                    "size": int(body.get("size") or 0), "contentId": cid, "inline": bool(cid) and p.get("mimeType", "") in INLINE_TYPES})
    return out


def addresses(value: str) -> list:
    from email.utils import getaddresses
    return [a for _, a in getaddresses([human(value)]) if a]


def message_fields(m: dict) -> dict:
    """The header-level facts of one Gmail message (no body)."""
    p, labels = m.get("payload") or {}, m.get("labelIds", [])
    return {"id": m.get("id", ""), "threadId": m.get("threadId", ""), "from": human(header(p, "From")), "to": human(header(p, "To")),
            "cc": human(header(p, "Cc")), "subject": human(header(p, "Subject")) or "(no subject)", "snippet": html.unescape(m.get("snippet", "")),
            "date": iso(m.get("internalDate")), "dateHeader": header(p, "Date"), "unread": "UNREAD" in labels, "starred": "STARRED" in labels,
            "important": "IMPORTANT" in labels, "labels": labels}


def _sender_name(value: str) -> str:
    from email.utils import parseaddr
    name, addr = parseaddr(value)
    return name or addr or value


def thread_row(t: dict) -> dict:
    """One list row for a thread, from its metadata-only messages."""
    msgs = sorted(t.get("messages") or [], key=lambda m: int(m.get("internalDate") or 0))
    if not msgs:
        return {}
    first, last = message_fields(msgs[0]), message_fields(msgs[-1])
    names = list(dict.fromkeys(_sender_name(message_fields(m)["from"]) for m in msgs))
    labels = sorted({lab for m in msgs for lab in m.get("labelIds", [])})
    return {"id": t.get("id", first["threadId"]), "threadId": t.get("id", first["threadId"]), "count": len(msgs), "from": ", ".join(names[-3:]),
            "subject": first["subject"], "snippet": last["snippet"], "date": last["date"], "unread": "UNREAD" in labels,
            "starred": "STARRED" in labels, "important": "IMPORTANT" in labels, "labels": labels, "ids": [m.get("id", "") for m in msgs]}


def message_view(m: dict, images: bool = False, cids: dict | None = None) -> dict:
    """A full message as a plain dict: headers, plain text, sanitised HTML document (or ''), attachments, unsubscribe links."""
    payload = m.get("payload") or {}
    text, markup = bodies(payload)
    atts = attachments_of(payload)
    shown = sanitize(markup, images, cids) if markup else {"html": "", "blockedImages": 0}
    if text is None:
        text = strip_html(markup) if markup else ""
    inline_used = {a["contentId"] for a in atts if a["inline"] and markup and a["contentId"] in (cids or {})}
    return {**message_fields(m), "bcc": human(header(payload, "Bcc")), "replyTo": human(header(payload, "Reply-To")),
            "messageId": header(payload, "Message-ID").strip(), "inReplyTo": header(payload, "In-Reply-To").strip(),
            "references": header(payload, "References").strip(), "text": text[:MAX_TEXT], "html": shown["html"], "blockedImages": shown["blockedImages"],
            "attachments": [a for a in atts if a["contentId"] not in inline_used],
            "unsubscribe": unsubscribe_links(header(payload, "List-Unsubscribe"))}


class GmailOps:
    """Reads, searches, labels and message actions for Gmail. Every method returns plain dicts / lists."""

    def __init__(self, svc):
        self._s = svc

    def _call(self, method: str, path: str, body=None, idempotent: bool | None = None) -> dict:
        return self._s._call("google", method, f"{GMAIL}{path}", body, idempotent=idempotent)

    # ---- labels
    def labels(self) -> list:
        have = {x.get("id"): x for x in self._call("GET", "/labels").get("labels", [])}
        out = [{"id": i, "name": n, "kind": "folder", "color": ""} for i, n in FOLDERS]
        out += [{"id": i, "name": n, "kind": "category", "color": ""} for i, n in CATEGORIES if i in have]
        user = [x for x in have.values() if x.get("type") == "user"]
        out += [{"id": x["id"], "name": x.get("name", ""), "kind": "label", "color": (x.get("color") or {}).get("backgroundColor", "")}
                for x in sorted(user, key=lambda x: x.get("name", "").lower())]
        return out

    def unread_counts(self, ids=None) -> dict:
        ids = [check_label(i) for i in ids] if ids else [x["id"] for x in self.labels() if x["id"] != "ALL"]
        rows = self._s.pmap(lambda i: (i, self._call("GET", f"/labels/{i}")), ids)
        return {i: {"unread": int(r.get("threadsUnread") or 0), "total": int(r.get("threadsTotal") or 0)} for i, r in rows}

    def create_label(self, name: str) -> dict:
        r = self._call("POST", "/labels", {"name": clean_label_name(name), "labelListVisibility": "labelShow", "messageListVisibility": "show"})
        return {"id": r.get("id", ""), "name": r.get("name", ""), "kind": "label", "color": ""}

    def rename_label(self, label_id: str, name: str) -> dict:
        lid = self._user_label(label_id)
        r = self._call("PATCH", f"/labels/{lid}", {"name": clean_label_name(name)})
        return {"id": lid, "name": r.get("name", ""), "kind": "label", "color": ""}

    def delete_label(self, label_id: str) -> None:
        self._call("DELETE", f"/labels/{self._user_label(label_id)}")

    @staticmethod
    def _user_label(label_id: str) -> str:
        lid = check_label(label_id)
        if lid in SYSTEM_IDS:
            raise MailError("Built-in labels can't be changed")
        return lid

    # ---- lists
    def search(self, label: str = "", query: str = "", page: str = "") -> dict:
        """One page of conversations. label: a label id ('' or 'ALL' = All Mail); query: Gmail search syntax (from:, has:attachment, is:unread, …)."""
        params = [("maxResults", PAGE_SIZE)]
        if label and label != "ALL":
            params.append(("labelIds", check_label(label)))
            if label in ("SPAM", "TRASH"):
                params.append(("includeSpamTrash", "true"))
        if clean_query(query):
            params.append(("q", clean_query(query)))
        if check_page(page):
            params.append(("pageToken", page))
        listing = self._call("GET", f"/threads?{urlencode(params)}")
        meta = "&".join(f"metadataHeaders={h}" for h in LIST_HEADERS)
        rows = self._s.pmap(lambda t: self._call("GET", f"/threads/{check_id(t['id'])}?format=metadata&{meta}"), listing.get("threads", []))
        return {"threads": [r for r in map(thread_row, rows) if r], "next": listing.get("nextPageToken", ""), "estimate": int(listing.get("resultSizeEstimate") or 0)}

    # ---- reading
    def message(self, message_id: str, images: bool = False) -> dict:
        return self._render(self._call("GET", f"/messages/{check_id(message_id)}?format=full"), images)

    def thread(self, thread_id: str, images: bool = False) -> dict:
        """A conversation: {id, subject, messages: [full message dicts, oldest first]}."""
        t = self._call("GET", f"/threads/{check_id(thread_id)}?format=full")
        msgs = sorted(t.get("messages") or [], key=lambda m: int(m.get("internalDate") or 0))
        views = [self._render(m, images) for m in msgs]
        return {"id": t.get("id", thread_id), "subject": views[0]["subject"] if views else "", "messages": views}

    def _render(self, raw: dict, images: bool) -> dict:
        _, markup = bodies(raw.get("payload") or {})
        cids = self._inline_images(raw) if markup and "cid:" in markup.lower() else {}
        return message_view(raw, images, cids)

    def _inline_images(self, raw: dict) -> dict:
        out, total = {}, 0
        for a in attachments_of(raw.get("payload") or {}):
            if not a["inline"] or not a["contentId"] or a["size"] > INLINE_IMG_MAX or len(out) >= INLINE_COUNT_MAX or total + a["size"] > INLINE_TOTAL_MAX:
                continue
            try:
                data = self.attachment_bytes(raw.get("id", ""), a["id"], a["partId"], INLINE_IMG_MAX)
            except MailError:
                continue
            total += len(data)
            out[a["contentId"]] = f"data:{a['mimeType']};base64,{base64.b64encode(data).decode()}"
        return out

    def attachment_bytes(self, message_id: str, attachment_id: str, part_id: str = "", limit: int = 25 * 1024 * 1024) -> bytes:
        mid = check_id(message_id)
        if attachment_id:
            r = self._call("GET", f"/messages/{mid}/attachments/{check_long_id(attachment_id)}")
            data = b64bytes(r.get("data", ""))
        else:
            data = self._inline_part(mid, part_id)
        if len(data) > limit:
            raise MailError("That attachment is too large")
        return data

    def _inline_part(self, mid: str, part_id: str) -> bytes:
        raw = self._call("GET", f"/messages/{mid}?format=full")
        for p in walk(raw.get("payload") or {}):
            if p.get("partId") == part_id and (p.get("body") or {}).get("data") is not None:
                return b64bytes(p["body"]["data"])
        raise MailError("That attachment is no longer available")

    # ---- actions
    def modify(self, ids: list, add: list = (), remove: list = ()) -> None:
        """Add and remove labels on messages (ids: message ids, up to 1000 at once). Read/star/archive/spam are all label changes."""
        ids = check_ids(ids)
        add, remove = [check_label(x) for x in add][:20], [check_label(x) for x in remove][:20]
        if not add and not remove:
            raise MailError("Nothing to change")
        if len(ids) == 1:
            self._call("POST", f"/messages/{ids[0]}/modify", {"addLabelIds": add, "removeLabelIds": remove}, idempotent=True)
            return
        for i in range(0, len(ids), MAX_BATCH):
            self._call("POST", "/messages/batchModify", {"ids": ids[i:i + MAX_BATCH], "addLabelIds": add, "removeLabelIds": remove}, idempotent=True)

    def trash(self, ids: list, undo: bool = False) -> None:
        verb = "untrash" if undo else "trash"
        self._s.pmap(lambda i: self._call("POST", f"/messages/{i}/{verb}", idempotent=True), check_ids(ids, 200))

    def delete_forever(self, ids: list) -> None:
        """Permanently delete. Gmail only allows this with its full-access scope; without it the user gets a clear message."""
        self._call("POST", "/messages/batchDelete", {"ids": check_ids(ids)})
