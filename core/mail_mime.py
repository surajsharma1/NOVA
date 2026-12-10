"""Building outgoing e-mail: address validation, header-injection protection and MIME assembly (text + HTML alternative, attachments,
reply/forward threading headers). Pure logic with no I/O; every value that ends up in a header is checked here."""
import html
import mimetypes
import os
import re
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import getaddresses

from core.mail_oauth import MailError
from core.webapps import valid_email

MAX_RECIPIENTS = 100
MAX_SUBJECT = 300
MAX_BODY = 1_000_000
MAX_TOTAL = 25 * 1024 * 1024                          # Gmail's limit for one message, attachments included
BLOCKED_EXT = (".exe", ".msi", ".bat", ".cmd", ".scr", ".com", ".dll", ".sh", ".desktop", ".jar")
_MSGID = re.compile(r"<[^<>\s]{1,300}>\Z")
_BIDI = re.compile(r"[​-‏‪-‮⁦-⁩﻿\x00-\x1f\x7f]")


def one_line(value, what: str, limit: int = MAX_SUBJECT) -> str:
    """A header value: a single short line. CR/LF (header injection) and control characters are refused, not silently dropped."""
    text = str(value or "").strip()
    if "\r" in text or "\n" in text or "\x00" in text:
        raise MailError(f"The {what} must be a single line")
    if len(text) > limit:
        raise MailError(f"The {what} is too long")
    return text


def parse_addresses(value, what: str = "recipient") -> list:
    """'Ann <a@x.com>, b@y.com' -> [('Ann', 'a@x.com'), ('', 'b@y.com')]. Also accepts a list of such strings. Invalid addresses raise."""
    raw = value if isinstance(value, list) else [value or ""]
    parts = [one_line(v, what, 2000) for v in raw]
    out = []
    for name, addr in getaddresses(parts):
        if not name and not addr:
            continue
        if not valid_email(addr) or _BIDI.search(name):
            raise MailError(f"“{(addr or name)[:60]}” isn't a valid e-mail address")
        out.append((name.strip(), addr.strip()))
    if len(out) > MAX_RECIPIENTS:
        raise MailError("Too many recipients")
    return out


def _addresses(pairs: list) -> list:
    return [Address(display_name=n, addr_spec=a) for n, a in pairs]


def message_id(value, what: str = "message id") -> str:
    text = one_line(value, what, 400)
    if text and not _MSGID.match(text):
        raise MailError(f"The {what} isn't valid")
    return text


def references(value) -> str:
    """A space-separated list of <message-ids>, each validated."""
    ids = one_line(value, "references", 4000).split()
    return " ".join(message_id(i, "reference") for i in ids[-20:])


def safe_filename(name: str) -> str:
    """A file name that cannot escape its folder, hide an executable or spoof its extension."""
    name = _BIDI.sub("", os.path.basename(str(name or "").replace("\\", "/"))).strip().lstrip(".") or "attachment"
    name = re.sub(r'[<>:"|?*]', "_", name)[:120]
    return name + ".download" if name.lower().endswith(BLOCKED_EXT) else name


def text_to_html(text: str) -> str:
    """Plain text as simple HTML: escaped, line breaks kept, lines starting with '>' grouped into blockquotes."""
    out, quoted = [], []

    def flush():
        if quoted:
            out.append("<blockquote>" + "<br>".join(quoted) + "</blockquote>")
            quoted.clear()

    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if line.startswith(">"):
            quoted.append(html.escape(line.lstrip("> ").rstrip()))
        else:
            flush()
            out.append(html.escape(line) + "<br>")
    flush()
    return '<div dir="auto">' + "".join(out) + "</div>"


def _attach(msg: EmailMessage, items: list) -> None:
    total = 0
    for item in items:
        data, name = item["data"], safe_filename(item["name"])
        total += len(data)
        if total > MAX_TOTAL:
            raise MailError("Attachments are over Gmail's 25 MB limit")
        mime = item.get("mime") or mimetypes.guess_type(name)[0] or "application/octet-stream"
        main, _, sub = mime.partition("/")
        msg.add_attachment(data, maintype=main or "application", subtype=sub or "octet-stream", filename=name)


def build_message(sender: str, to: list, subject: str, text: str, *, cc: list = (), bcc: list = (), html_body: str = "",
                  attachments: list = (), in_reply_to: str = "", refs: str = "", draft: bool = False) -> bytes:
    """The RFC 5322 bytes of a message. `to`/`cc`/`bcc` are [(name, addr)] from parse_addresses; `attachments` are {name, mime, data}.

    Plain text and HTML go out as multipart/alternative (inside multipart/mixed when there are attachments). Non-ASCII subjects, names and file names
    are encoded (RFC 2047 / RFC 2231) by the standard library's modern policy. A draft may have no recipients yet."""
    if not (to or cc or bcc or draft):
        raise MailError("Add at least one recipient")
    msg = EmailMessage()
    if sender:
        msg["From"] = one_line(sender, "sender", 320)
    for header, pairs in (("To", to), ("Cc", cc), ("Bcc", bcc)):
        if pairs:
            msg[header] = _addresses(list(pairs))
    msg["Subject"] = one_line(subject, "subject")
    if in_reply_to:
        msg["In-Reply-To"] = message_id(in_reply_to, "reply id")
    if refs:
        msg["References"] = references(refs)
    body = str(text or "")[:MAX_BODY]
    msg.set_content(body)
    msg.add_alternative(html_body or text_to_html(body), subtype="html")
    _attach(msg, list(attachments))
    return msg.as_bytes()


def prefixed(subject: str, prefix: str) -> str:
    """'Re: x' / 'Fwd: x' without doubling the prefix."""
    s = " ".join(str(subject or "").split())
    return s if re.match(rf"{prefix}\s*:", s, re.I) else f"{prefix}: {s}".strip()


def quote_text(sender: str, date: str, body: str) -> str:
    lines = "\n".join("> " + line if line else ">" for line in str(body or "").strip().splitlines())
    return f"On {date}, {sender} wrote:\n{lines}"


def forward_text(headers: dict, body: str) -> str:
    head = "\n".join(f"{label}: {headers.get(key, '')}" for label, key in (("From", "from"), ("Date", "date"), ("Subject", "subject"), ("To", "to")))
    return f"---------- Forwarded message ---------\n{head}\n\n{str(body or '').strip()}"


def unsubscribe_links(header: str) -> dict:
    """List-Unsubscribe: <https://…>, <mailto:…> -> {'url': first https link or '', 'mailto': first mailto or ''}."""
    found = re.findall(r"<([^<>\s]{1,2000})>", header or "")
    url = next((u for u in found if u.lower().startswith("https://")), "")
    mail = next((u for u in found if u.lower().startswith("mailto:")), "")
    return {"url": url, "mailto": mail}
