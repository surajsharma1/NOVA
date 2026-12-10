import email
import json
from email import policy

import pytest

from core.mail_oauth import MailError
from mailfake import b64, make_service, meta_msg

G = "https://gmail.googleapis.com/gmail/v1/users/me"
UP = "https://gmail.googleapis.com/upload/gmail/v1/users/me"


@pytest.fixture
def env(tmp_path):
    return make_service(tmp_path / "dl")


def raw_of(call):
    body = json.loads(call["body"])
    msg = body.get("raw") or (body.get("message") or {}).get("raw")
    return email.message_from_bytes(__import__("base64").urlsafe_b64decode(msg + "=="), policy=policy.default), body


def original(headers=None, **kw):
    h = {"From": "Ann <ann@x.com>", "To": "me@example.com, Dan <dan@x.com>", "Cc": "cc@x.com, ME@example.com", "Subject": "Plan", "Message-ID": "<o1@x>",
         "References": "<o0@x>", "Date": "Mon, 1 Jan 2024 10:00:00 +0000", **(headers or {})}
    parts = [{"mimeType": "text/plain", "body": {"data": b64("original text\nline2")}},
             {"mimeType": "application/pdf", "filename": "a.pdf", "partId": "1", "body": {"attachmentId": "AT1", "size": 3}}]
    return {"id": "o1", "threadId": "t9", "labelIds": ["INBOX"], "internalDate": "1704103200000",
            "payload": {"mimeType": "multipart/mixed", "headers": [{"name": k, "value": v} for k, v in h.items()], "parts": parts}, **kw}


def test_reply_context_threads_and_quotes(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/o1?", body=original({"Reply-To": "Reply <rt@x.com>"}))
    c = svc.compose_context("google", "o1", "reply")
    assert c["to"] == "Reply <rt@x.com>" and c["cc"] == "" and c["subject"] == "Re: Plan" and c["threadId"] == "t9"
    assert c["inReplyTo"] == "<o1@x>" and c["references"] == "<o0@x> <o1@x>"
    assert c["body"].startswith("\n\nOn Mon, 1 Jan 2024 10:00:00 +0000, Ann <ann@x.com> wrote:\n> original text\n> line2") and c["keep"] == []


def test_reply_all_excludes_me_and_dedupes(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/o1?", body=original())
    c = svc.compose_context("google", "o1", "reply_all")
    assert c["to"] == "Ann <ann@x.com>, Dan <dan@x.com>" and c["cc"] == "cc@x.com"


def test_replying_to_my_own_message_answers_its_recipients(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/o1?", body=original({"From": "me@example.com", "To": "bob@x.com"}))
    assert svc.compose_context("google", "o1", "reply")["to"] == "bob@x.com"


def test_forward_context_carries_attachments(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/o1?", body=original())
    c = svc.compose_context("google", "o1", "forward")
    assert c["subject"] == "Fwd: Plan" and c["to"] == "" and c["threadId"] == "" and "Forwarded message" in c["body"] and "original text" in c["body"]
    assert c["keep"][0]["attachmentId"] == "AT1" and c["keep"][0]["messageId"] == "o1"
    with pytest.raises(MailError):
        svc.compose_context("google", "o1", "nonsense")


def test_send_message_builds_a_valid_threaded_multipart_mail(env, tmp_path):
    svc, http, *_ = env
    f = tmp_path / "résumé.txt"
    f.write_text("hello file")
    http.on("POST", f"{G}/messages/send", body={"id": "s1", "threadId": "t9"})
    out = svc.send_message("google", {"to": "Bob <bob@x.com>", "cc": "c@x.com", "bcc": "d@x.com", "subject": "Grüße", "body": "héllo\n> q", "threadId": "t9",
                                      "inReplyTo": "<o1@x>", "references": "<o0@x> <o1@x>", "attachments": [{"path": str(f)}]})
    assert out == {"id": "s1", "threadId": "t9"}
    m, body = raw_of(http.calls[-1])
    assert body["threadId"] == "t9" and m["In-Reply-To"] == "<o1@x>" and m["References"] == "<o0@x> <o1@x>" and m["Subject"] == "Grüße" and m["Bcc"] == "d@x.com"
    assert m.get_content_type() == "multipart/mixed"
    assert list(m.iter_attachments())[0].get_filename() == "résumé.txt"
    assert m.get_body(("plain",)).get_content().startswith("héllo")


def test_send_message_validation(env, tmp_path):
    svc, http, *_ = env
    for bad in ({"to": "nobody", "subject": "s"}, {"to": "", "subject": "s"}, {"to": "a@x.com", "subject": "s\r\nBcc: e@x.com"},
                {"to": "a@x.com", "subject": "s", "inReplyTo": "bad"}, {"to": "a@x.com", "subject": "s", "attachments": [{"path": str(tmp_path / "missing")}]},
                {"to": "a@x.com", "subject": "s", "threadId": "../x"}):
        with pytest.raises(MailError):
            svc.send_message("google", bad)
    assert not http.calls


def test_big_messages_use_the_multipart_upload_endpoint(env, tmp_path):
    svc, http, *_ = env
    f = tmp_path / "big.bin"
    f.write_bytes(b"0" * (4 * 1024 * 1024))
    http.on("POST", f"{UP}/messages/send", body={"id": "s2"})
    svc.send_message("google", {"to": "a@x.com", "subject": "big", "body": "x", "threadId": "t1", "attachments": [{"path": str(f)}]})
    call = http.calls[-1]
    assert call["url"].endswith("/messages/send?uploadType=multipart") and isinstance(call["body"], bytes)
    assert call["headers"]["Content-Type"].startswith("multipart/related; boundary=")
    assert b'{"threadId": "t1"}' in call["body"] and b"message/rfc822" in call["body"]


def test_over_25mb_is_refused_before_any_network_call(env, tmp_path):
    svc, http, *_ = env
    f = tmp_path / "huge.bin"
    with open(f, "wb") as fh:
        fh.truncate(26 * 1024 * 1024)
    with pytest.raises(MailError, match="25 MB"):
        svc.send_message("google", {"to": "a@x.com", "subject": "s", "attachments": [{"path": str(f)}]})
    assert not http.calls


def test_sending_from_a_draft_removes_the_draft(env):
    svc, http, *_ = env
    http.on("POST", f"{G}/messages/send", body={"id": "s1"})
    http.on("DELETE", f"{G}/drafts/d1", status=204)
    svc.send_message("google", {"to": "a@x.com", "subject": "s", "draftId": "d1"})
    assert http.sent("DELETE", "/drafts/d1")
    http.routes.pop()
    http.on("DELETE", f"{G}/drafts/d1", status=404, body={})
    svc.send_message("google", {"to": "a@x.com", "subject": "s", "draftId": "d1"})          # an already-gone draft is not a failure


def test_reply_and_forward_conveniences_send_in_one_call(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/o1?", body=original())
    http.on("GET", f"{G}/messages/o1/attachments/AT1", body={"data": b64(b"pdf")})
    http.on("POST", f"{G}/messages/send", body={"id": "s1", "threadId": "t9"})
    svc.reply("google", "o1", "Thanks!")
    m, body = raw_of(http.calls[-1])
    assert body["threadId"] == "t9" and m["To"] == "Ann <ann@x.com>" and m["Subject"] == "Re: Plan" and m.get_body(("plain",)).get_content().startswith("Thanks!")
    svc.forward("google", "o1", "zed@x.com", "FYI")
    m, body = raw_of(http.calls[-1])
    assert "threadId" not in body and m["Subject"] == "Fwd: Plan" and list(m.iter_attachments())[0].get_filename() == "a.pdf"


# ---------- drafts
def test_draft_create_update_list_get_delete(env):
    svc, http, *_ = env
    http.on("POST", f"{G}/drafts", body={"id": "d1", "message": {"id": "dm1", "threadId": "dt1"}})
    r = svc.save_draft("google", {"to": "half-typed, ok@x.com", "subject": "wip", "body": "text"})        # a half-typed address must not block autosave
    assert r == {"draftId": "d1", "id": "dm1", "threadId": "dt1"}
    m, body = raw_of(http.calls[-1])
    assert m["To"] == "ok@x.com" and "raw" in body["message"]
    svc.save_draft("google", {"subject": "no recipients yet"})
    http.on("PUT", f"{G}/drafts/d1", body={"id": "d1", "message": {"id": "dm2", "threadId": "dt1"}})
    assert svc.save_draft("google", {"draftId": "d1", "to": "ok@x.com", "body": "more"})["id"] == "dm2"

    http.on("GET", f"{G}/drafts?", body={"drafts": [{"id": "d1", "message": {"id": "dm2"}}], "nextPageToken": "n"})
    http.on("GET", f"{G}/messages/dm2?", body={**meta_msg("dm2", "dt1", ["DRAFT"], 5000, "wip"), })
    out = svc.drafts("google")
    row = out["threads"][0]
    assert out["next"] == "n" and row["draftId"] == "d1" and row["isDraft"] and row["ids"] == ["dm2"] and row["subject"] == "wip"

    http.on("GET", f"{G}/drafts/d1?format=full", body={"id": "d1", "message": {"id": "dm2", "threadId": "dt1", "internalDate": "0", "payload": {
        "mimeType": "multipart/mixed", "headers": [{"name": "To", "value": "ok@x.com"}, {"name": "Subject", "value": "wip"}], "parts": [
            {"mimeType": "text/html", "body": {"data": b64("<p>only html</p>")}},
            {"mimeType": "text/plain", "filename": "n.txt", "partId": "1", "body": {"attachmentId": "AT9", "size": 5}}]}}})
    d = svc.get_draft("google", "d1")
    assert d["to"] == "ok@x.com" and d["body"] == "only html" and d["keep"][0]["attachmentId"] == "AT9" and d["keep"][0]["messageId"] == "dm2" and d["draftId"] == "d1"
    http.on("DELETE", f"{G}/drafts/d1", status=204)
    svc.delete_draft("google", "d1")
    with pytest.raises(MailError):
        svc.get_draft("google", "a/b")


# ---------- attachments + links + signature
def test_save_attachment_is_safe_and_never_overwrites(env, tmp_path):
    svc, http, _, opened, _ = env
    http.on("GET", f"{G}/messages/m1/attachments/AT1", body={"data": b64(b"content")})
    a = svc.save_attachment("google", "m1", "AT1", "../../evil.exe")
    assert a["name"] == "evil.exe.download" and a["path"].startswith(str(tmp_path / "dl")) and open(a["path"], "rb").read() == b"content"
    b = svc.save_attachment("google", "m1", "AT1", "../../evil.exe")
    assert b["name"] == "evil.exe (1).download" and b["path"] != a["path"]
    c = svc.save_attachment("google", "m1", "AT1", "report.pdf", folder=str(tmp_path))
    d = svc.save_attachment("google", "m1", "AT1", "report.pdf", folder=str(tmp_path))
    assert c["path"] == str(tmp_path / "report.pdf") and d["name"] == "report (1).pdf"
    with pytest.raises(MailError, match="exists"):
        svc.save_attachment("google", "m1", "AT1", "x.txt", folder=str(tmp_path / "nope"))
    svc.open_saved(c["path"])
    assert opened == [c["path"]]
    for path in ("/etc/passwd", str(tmp_path / "other.txt")):
        with pytest.raises(MailError):
            svc.open_saved(path)


def test_save_attachment_size_cap(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/m1/attachments/BIG", body={"data": b64(b"0" * (26 * 1024 * 1024))})
    with pytest.raises(MailError, match="too large"):
        svc.save_attachment("google", "m1", "BIG", "big.bin")


def test_links_open_in_the_browser_only_when_http(env):
    svc, _, _, opened, _ = env
    svc.open_link("https://example.com/a?b=1")
    svc.open_link("http://example.com")
    assert opened == ["https://example.com/a?b=1", "http://example.com"]
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "mailto:a@b.com", "https://x.com/a b", "", "ftp://x.com"):
        with pytest.raises(MailError):
            svc.open_link(bad)


def test_signature_is_stored_in_settings(env):
    svc, _, _, _, settings = env
    assert svc.signature() == ""
    assert svc.set_signature("  Ann\r\nCEO ") == "Ann\nCEO" and svc.signature() == "Ann\nCEO" and settings.get("mail_signature") == "Ann\nCEO"
    assert len(svc.set_signature("x" * 5000)) == 2000


# ---------- Outlook keeps working
def test_outlook_parity_search_read_state_and_trash(tmp_path):
    svc, http, *_ = make_service(tmp_path, "microsoft")
    g = "https://graph.microsoft.com/v1.0"
    http.on("GET", f"{g}/me/mailFolders/inbox/messages?", body={"value": [{"id": "o1", "subject": "S", "bodyPreview": "p", "isRead": False, "receivedDateTime": "2024", "from": {}}]})
    rows = svc.search("microsoft", "INBOX")["threads"]
    assert rows[0]["ids"] == ["o1"] and rows[0]["unread"] and rows[0]["count"] == 1
    with pytest.raises(MailError, match="Outlook"):
        svc.search("microsoft", "SENT")
    http.on("PATCH", f"{g}/me/messages/o1", body={})
    svc.mark_read("microsoft", "o1")
    svc.mark_unread("microsoft", ["o1"])
    assert [json.loads(c["body"]) for c in http.sent("PATCH", "/o1")] == [{"isRead": True}, {"isRead": False}]
    http.on("POST", f"{g}/me/messages/o1/move", body={})
    svc.trash("microsoft", ["o1"])
    assert json.loads(http.calls[-1]["body"]) == {"destinationId": "deleteditems"}
