"""Gmail writing: reply / reply-all / forward context, sending, drafts and saving attachments (ComposeOps).

A 'draft' dict (what the UI edits) has: to, cc, bcc (address strings), subject, body (plain text), html (optional), threadId, inReplyTo, references,
attachments [{path}] (local files picked by the user), keep [{messageId, attachmentId, partId, filename, mimeType}] (existing mail attachments to carry
over, e.g. when forwarding) and draftId (when it came from a saved draft)."""
import base64
import json
import os
from email.utils import formataddr, getaddresses
from pathlib import Path

from core.mail_gmail import GMAIL, PAGE_SIZE, attachments_of, check_id, check_page, header, human, iso, message_fields, message_view, bodies, strip_html
from core.mail_mime import (MAX_TOTAL, build_message, forward_text, message_id, one_line, parse_addresses, prefixed, quote_text, references,
                            safe_filename)
from core.mail_oauth import MailError

UPLOAD = "https://gmail.googleapis.com/upload/gmail/v1/users/me"
JSON_LIMIT = 3 * 1024 * 1024        # bigger messages go through the multipart upload endpoint
SAVE_LIMIT = MAX_TOTAL
MAX_SIGNATURE = 2000


def _pairs_text(pairs: list) -> str:
    return ", ".join(formataddr((n, a)) if n else a for n, a in pairs)


def _read_local(path) -> dict:
    p = Path(str(path or "")).expanduser()
    try:
        if not p.is_file():
            raise MailError("One of the attachments isn't a file")
        size = p.stat().st_size
        if size > MAX_TOTAL:
            raise MailError(f"“{p.name[:60]}” is over Gmail's 25 MB limit")
        return {"name": p.name, "mime": "", "data": p.read_bytes()}
    except OSError:
        raise MailError(f"Couldn't read “{p.name[:60]}”") from None


def _lenient(value, what: str) -> list:
    """Addresses for a draft being typed: the valid ones are kept, half-typed ones are left out."""
    out = []
    for part in (value if isinstance(value, list) else str(value or "").split(",")):
        try:
            out += parse_addresses(part, what)
        except MailError:
            continue
    return out


class ComposeOps:
    def __init__(self, svc, gmail):
        self._s, self._g = svc, gmail

    def _call(self, method, path, body=None, idempotent=None):
        return self._s._call("google", method, f"{GMAIL}{path}", body, idempotent=idempotent)

    # ---- reply / forward
    def compose_context(self, message_id_: str, mode: str) -> dict:
        """Pre-filled fields for 'reply', 'reply_all' or 'forward' of a message: to, cc, subject, body (quoted original), threading ids, attachments to carry."""
        if mode not in ("reply", "reply_all", "forward"):
            raise MailError("Choose reply, reply all or forward")
        mid = check_id(message_id_)
        raw = self._call("GET", f"/messages/{mid}?format=full")
        v = message_view(raw)
        own = (self._s.email("google") or "").lower()
        base = {"to": "", "cc": "", "bcc": "", "subject": "", "body": "", "threadId": "", "inReplyTo": "", "references": "", "keep": [], "attachments": []}
        if mode == "forward":
            kept = [{"messageId": mid, "attachmentId": a["id"], "partId": a["partId"], "filename": a["filename"], "mimeType": a["mimeType"],
                     "size": a["size"]} for a in attachments_of(raw.get("payload") or {})]
            return {**base, "subject": prefixed(v["subject"], "Fwd"), "keep": kept,
                    "body": "\n\n" + forward_text({"from": v["from"], "date": v["dateHeader"] or v["date"], "subject": v["subject"], "to": v["to"]}, v["text"])}
        sender = getaddresses([v["replyTo"] or v["from"]])
        if own and any(a.lower() == own for _, a in sender):
            sender = getaddresses([v["to"]])               # replying to your own message answers its recipients
        to, cc = list(sender), []
        if mode == "reply_all":
            to += getaddresses([v["to"]])
            cc += getaddresses([v["cc"]])
        to, cc = self._dedupe(to, own), self._dedupe(cc, own, {a.lower() for _, a in to})
        mid_header = message_id(v["messageId"]) if v["messageId"].startswith("<") else ""
        refs = " ".join(t for t in (v["references"] + " " + mid_header).split() if t.startswith("<") and t.endswith(">"))
        return {**base, "to": _pairs_text(to), "cc": _pairs_text(cc), "subject": prefixed(v["subject"], "Re"), "threadId": v["threadId"],
                "inReplyTo": mid_header, "references": " ".join(refs.split()[-20:]),
                "body": "\n\n" + quote_text(v["from"], v["dateHeader"] or v["date"], v["text"])}

    @staticmethod
    def _dedupe(pairs: list, own: str, seen: set | None = None) -> list:
        seen, out = set(seen or ()), []
        for name, addr in pairs:
            key = addr.lower()
            if addr and key != own and key not in seen:
                seen.add(key)
                out.append((name, addr))
        return out

    # ---- building
    def _build(self, d: dict, draft: bool) -> tuple:
        """(rfc822 bytes, threadId) for a draft dict."""
        pick = _lenient if draft else parse_addresses
        subject = one_line(d.get("subject", ""), "subject")
        files = [_read_local(a.get("path")) for a in (d.get("attachments") or []) if isinstance(a, dict)]
        files += [self._carried(k) for k in (d.get("keep") or []) if isinstance(k, dict)]
        raw = build_message(self._s.email("google"), pick(d.get("to", ""), "recipient"), subject, str(d.get("body") or ""), cc=pick(d.get("cc", ""), "Cc"),
                            bcc=pick(d.get("bcc", ""), "Bcc"), html_body=str(d.get("html") or ""), attachments=files, draft=draft,
                            in_reply_to=message_id(d.get("inReplyTo", "")) if d.get("inReplyTo") else "",
                            refs=references(d.get("references", "")) if d.get("references") else "")
        if len(raw) > MAX_TOTAL:
            raise MailError("The message is over Gmail's 25 MB limit")
        thread = d.get("threadId") or ""
        return raw, (check_id(thread) if thread else "")

    def _carried(self, k: dict) -> dict:
        data = self._g.attachment_bytes(k.get("messageId", ""), k.get("attachmentId", ""), k.get("partId", ""), MAX_TOTAL)
        return {"name": k.get("filename") or "attachment", "mime": str(k.get("mimeType") or ""), "data": data}

    def _post_message(self, method: str, path: str, wrap: str, raw: bytes, thread: str) -> dict:
        """Send the message bytes to Gmail: as JSON for small ones, through the multipart upload endpoint for big ones."""
        meta = {"threadId": thread} if thread else {}
        if len(raw) <= JSON_LIMIT:
            msg = {"raw": base64.urlsafe_b64encode(raw).decode(), **meta}
            return self._call(method, path, {wrap: msg} if wrap else msg)
        boundary = "nova" + base64.b32encode(os.urandom(10)).decode().lower()
        head = json.dumps({wrap: meta} if wrap else meta).encode()
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode() + head
                + f"\r\n--{boundary}\r\nContent-Type: message/rfc822\r\n\r\n".encode() + raw + f"\r\n--{boundary}--".encode())
        return self._s._call("google", method, f"{UPLOAD}{path}?uploadType=multipart", raw=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})

    # ---- sending
    def send_message(self, d: dict) -> dict:
        """Validate and send a draft dict. Returns {id, threadId}. If it came from a saved draft, that draft is removed afterwards."""
        raw, thread = self._build(d, draft=False)
        sent = self._post_message("POST", "/messages/send", "", raw, thread)
        if d.get("draftId"):
            try:
                self.delete_draft(d["draftId"])
            except MailError:
                pass                                          # the mail is sent; a draft that is already gone is not a failure
        return {"id": sent.get("id", ""), "threadId": sent.get("threadId", thread)}

    # ---- drafts
    def save_draft(self, d: dict) -> dict:
        """Create (no draftId) or replace (draftId) a draft. Returns {draftId, id, threadId}."""
        raw, thread = self._build(d, draft=True)
        did = check_id(d["draftId"]) if d.get("draftId") else ""
        r = self._post_message("PUT" if did else "POST", f"/drafts/{did}" if did else "/drafts", "message", raw, thread)
        msg = r.get("message") or {}
        return {"draftId": r.get("id", did), "id": msg.get("id", ""), "threadId": msg.get("threadId", thread)}

    def drafts(self, page: str = "") -> dict:
        """One page of drafts as list rows (isDraft true, draftId set)."""
        qs = f"?maxResults={PAGE_SIZE}" + (f"&pageToken={check_page(page)}" if check_page(page) else "")
        listing = self._call("GET", f"/drafts{qs}")
        meta = "&".join(f"metadataHeaders={h}" for h in ("To", "Subject", "Date"))
        items = listing.get("drafts", [])
        rows = self._s.pmap(lambda x: (x, self._call("GET", f"/messages/{check_id((x.get('message') or {}).get('id', ''))}?format=metadata&{meta}")), items)
        out = []
        for x, m in rows:
            f = message_fields(m)
            out.append({"id": f["id"], "threadId": f["threadId"], "draftId": x.get("id", ""), "isDraft": True, "count": 1, "from": f["to"] or "(no recipient)",
                        "subject": f["subject"] if header(m.get("payload") or {}, "Subject") else "(no subject)", "snippet": f["snippet"], "date": f["date"],
                        "unread": False, "starred": False, "important": False, "labels": ["DRAFT"], "ids": [f["id"]]})
        return {"threads": out, "next": listing.get("nextPageToken", ""), "estimate": int(listing.get("resultSizeEstimate") or 0)}

    def get_draft(self, draft_id: str) -> dict:
        """A saved draft as an editable draft dict (see the module doc)."""
        r = self._call("GET", f"/drafts/{check_id(draft_id)}?format=full")
        m = r.get("message") or {}
        payload = m.get("payload") or {}
        text, markup = bodies(payload)
        keep = [{"messageId": m.get("id", ""), "attachmentId": a["id"], "partId": a["partId"], "filename": a["filename"], "mimeType": a["mimeType"], "size": a["size"]}
                for a in attachments_of(payload)]
        return {"draftId": r.get("id", draft_id), "messageId": m.get("id", ""), "threadId": m.get("threadId", ""), "to": human(header(payload, "To")),
                "cc": human(header(payload, "Cc")), "bcc": human(header(payload, "Bcc")), "subject": human(header(payload, "Subject")),
                "body": text if text is not None else strip_html(markup or ""), "inReplyTo": header(payload, "In-Reply-To").strip(),
                "references": header(payload, "References").strip(), "keep": keep, "attachments": [], "date": iso(m.get("internalDate"))}

    def delete_draft(self, draft_id: str) -> None:
        self._call("DELETE", f"/drafts/{check_id(draft_id)}")

    # ---- saving attachments
    def save_attachment(self, message_id_: str, attachment_id: str, filename: str, folder: str, part_id: str = "", mime: str = "") -> dict:
        """Save an attachment into `folder` under a safe name that never overwrites a file. Returns {path, name, size}."""
        data = self._g.attachment_bytes(message_id_, attachment_id, part_id, SAVE_LIMIT)
        name, target = safe_filename(filename), None
        folder_path = Path(folder)
        try:
            folder_path.mkdir(parents=True, exist_ok=True)
            for n in range(1, 200):
                stem, dot, ext = name.rpartition(".")
                candidate = folder_path / (name if n == 1 else (f"{stem} ({n - 1}).{ext}" if dot else f"{name} ({n - 1})"))
                try:
                    with open(candidate, "xb") as f:                 # 'x' = never overwrite, even if another save races us
                        f.write(data)
                    target = candidate
                    break
                except FileExistsError:
                    continue
        except OSError:
            if target:
                target.unlink(missing_ok=True)
            raise MailError("I couldn't save the file there") from None
        if target is None:
            raise MailError("I couldn't find a free file name")
        return {"path": str(target), "name": target.name, "size": len(data)}
