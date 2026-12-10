import json

import pytest

from core.mail_oauth import MailError
from mailfake import b64, make_service, meta_msg

G = "https://gmail.googleapis.com/gmail/v1/users/me"


@pytest.fixture
def env(tmp_path):
    return make_service(tmp_path / "dl")


def body_of(call):
    return json.loads(call["body"])


# ---------- labels
def test_labels_lists_folders_categories_and_user_labels(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/labels", body={"labels": [{"id": "INBOX", "type": "system"}, {"id": "CATEGORY_SOCIAL", "type": "system"},
                                                 {"id": "Label_2", "name": "work", "type": "user", "color": {"backgroundColor": "#fff"}},
                                                 {"id": "Label_1", "name": "Alpha", "type": "user"}, {"id": "CHAT", "type": "system"}]})
    out = svc.labels("google")
    assert [x["id"] for x in out[:8]] == ["INBOX", "STARRED", "IMPORTANT", "SENT", "DRAFT", "SPAM", "TRASH", "ALL"]
    assert [x["id"] for x in out[8:]] == ["CATEGORY_SOCIAL", "Label_1", "Label_2"] and out[-1]["color"] == "#fff" and out[8]["name"] == "Social"
    assert all(x["id"] != "CHAT" for x in out)


def test_unread_counts_fetches_each_label(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/labels/INBOX", body={"threadsUnread": 3, "threadsTotal": 40})
    http.on("GET", f"{G}/labels/Label_9", body={"threadsUnread": 0, "threadsTotal": 2})
    assert svc.unread_counts("google", ["INBOX", "Label_9"]) == {"INBOX": {"unread": 3, "total": 40}, "Label_9": {"unread": 0, "total": 2}}
    with pytest.raises(MailError):
        svc.unread_counts("google", ["../x"])


def test_unread_counts_defaults_to_every_label(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/labels", body={"labels": []})
    http.on("GET", f"{G}/labels/", body={"threadsUnread": 1, "threadsTotal": 2})
    assert "INBOX" in svc.unread_counts("google") and "ALL" not in svc.unread_counts("google")


def test_label_create_rename_delete_and_validation(env):
    svc, http, *_ = env
    http.on("POST", f"{G}/labels", body={"id": "Label_5", "name": "Receipts"})
    assert svc.create_label("google", "  Receipts ")["id"] == "Label_5"
    assert body_of(http.calls[-1])["name"] == "Receipts"
    http.on("PATCH", f"{G}/labels/Label_5", body={"name": "Bills"})
    assert svc.rename_label("google", "Label_5", "Bills")["name"] == "Bills"
    http.on("DELETE", f"{G}/labels/Label_5", status=204)
    svc.delete_label("google", "Label_5")
    for bad in ("", "x" * 101, "INBOX", "bad\x07name"):
        with pytest.raises(MailError):
            svc.create_label("google", bad)
    for system in ("INBOX", "SPAM"):
        with pytest.raises(MailError, match="Built-in"):
            svc.delete_label("google", system)
    http.on("POST", f"{G}/labels", status=409, body={"error": {"message": "Label name exists or conflicts"}})
    with pytest.raises(MailError, match="already exists"):
        svc.create_label("google", "dup")


# ---------- search + conversations
def thread_json(tid, msgs): return {"id": tid, "messages": msgs}


def test_search_builds_params_and_summarises_threads(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/threads?", body={"threads": [{"id": "t1"}, {"id": "t2"}], "nextPageToken": "NP2", "resultSizeEstimate": 99})
    http.on("GET", f"{G}/threads/t1?", body=thread_json("t1", [
        meta_msg("m2", "t1", ["INBOX", "UNREAD", "STARRED"], 2000, "Re: Plan", "Bob <bob@x.com>", "latest words"),
        meta_msg("m1", "t1", ["INBOX"], 1000, "Plan", "Ann <ann@x.com>")]))
    http.on("GET", f"{G}/threads/t2?", body=thread_json("t2", [meta_msg("m3", "t2", ["INBOX"], 3000, "", "plain@x.com")]))
    out = svc.search("google", "INBOX", "from:ann has:attachment is:unread", "TOK1")
    assert out["next"] == "NP2" and out["estimate"] == 99
    url = http.calls[0]["url"]
    assert "labelIds=INBOX" in url and "q=from%3Aann+has%3Aattachment+is%3Aunread" in url and "pageToken=TOK1" in url and "includeSpamTrash" not in url
    t1, t2 = out["threads"]
    assert (t1["id"], t1["count"], t1["subject"], t1["snippet"], t1["unread"], t1["starred"], t1["ids"]) == ("t1", 2, "Plan", "latest words", True, True, ["m1", "m2"])
    assert t1["from"] == "Ann, Bob" and t2["subject"] == "(no subject)" and t2["unread"] is False and "metadataHeaders=From" in http.calls[1]["url"]


def test_search_label_rules(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/threads?", body={})
    svc.search("google", "TRASH")
    assert "includeSpamTrash=true" in http.calls[-1]["url"]
    svc.search("google", "ALL", "x")
    assert "labelIds" not in http.calls[-1]["url"]
    svc.search("google", "", "label:work")
    assert "labelIds" not in http.calls[-1]["url"] and "label%3Awork" in http.calls[-1]["url"]
    for bad_label, bad_page in (("a b", ""), ("INBOX", "x y&z")):
        with pytest.raises(MailError):
            svc.search("google", bad_label, "", bad_page)


FULL = {"id": "m1", "threadId": "t1", "labelIds": ["INBOX", "UNREAD"], "internalDate": "1700000000000", "snippet": "s", "payload": {
    "mimeType": "multipart/mixed", "headers": [
        {"name": "From", "value": "Ann <ann@x.com>"}, {"name": "To", "value": "me@example.com"}, {"name": "Cc", "value": "c@x.com"},
        {"name": "Reply-To", "value": "r@x.com"}, {"name": "Subject", "value": "=?utf-8?q?Gr=C3=BC=C3=9Fe?="}, {"name": "Message-ID", "value": "<m1@x>"},
        {"name": "References", "value": "<m0@x>"}, {"name": "List-Unsubscribe", "value": "<mailto:u@x.com>, <https://x.com/u>"}],
    "parts": [
        {"mimeType": "multipart/alternative", "parts": [
            {"mimeType": "text/plain", "body": {"data": b64("plain body")}},
            {"mimeType": "text/html", "body": {"data": b64('<p onclick="x()">Hello</p><script>evil()</script><img src="https://t.example/p.png"><img src="cid:logo">')}}]},
        {"mimeType": "image/png", "filename": "logo.png", "partId": "2", "headers": [{"name": "Content-ID", "value": "<logo>"}], "body": {"attachmentId": "AT_LOGO", "size": 4}},
        {"mimeType": "application/pdf", "filename": "doc.pdf", "partId": "3", "body": {"attachmentId": "AT_DOC", "size": 1234}}]}}


def test_thread_renders_safe_html_blocks_images_and_lists_attachments(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/threads/t1?format=full", body={"id": "t1", "messages": [{**FULL, "id": "m2", "internalDate": "1700000005000"}, FULL]})
    http.on("GET", f"{G}/messages/m1/attachments/AT_LOGO", body={"data": b64(b"\x89PNG")})
    http.on("GET", f"{G}/messages/m2/attachments/AT_LOGO", body={"data": b64(b"\x89PNG")})
    t = svc.thread("google", "t1")
    assert [m["id"] for m in t["messages"]] == ["m1", "m2"] and t["subject"] == "Grüße"
    m = t["messages"][0]
    assert m["text"] == "plain body" and m["replyTo"] == "r@x.com" and m["cc"] == "c@x.com" and m["messageId"] == "<m1@x>" and m["references"] == "<m0@x>"
    assert "<script" not in m["html"] and "onclick" not in m["html"] and "t.example" not in m["html"] and m["blockedImages"] == 1 and "Hello" in m["html"]
    assert "data:image/png;base64," in m["html"]                                        # the cid image was inlined
    assert [a["filename"] for a in m["attachments"]] == ["doc.pdf"] and m["attachments"][0]["size"] == 1234
    assert m["unsubscribe"] == {"url": "https://x.com/u", "mailto": "mailto:u@x.com"} and m["unread"] is True


def test_images_load_only_when_asked(env):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/m1?format=full", body=FULL)
    http.on("GET", f"{G}/messages/m1/attachments/", body={"data": b64(b"\x89PNG")})
    assert "https://t.example/p.png" not in svc.get("google", "m1")["html"]
    assert "https://t.example/p.png" in svc.get("google", "m1", images=True)["html"]


def test_html_only_message_gets_a_plain_text_fallback_and_charsets_decode(env):
    svc, http, *_ = env
    latin = "caf\xe9".encode("latin-1")
    http.on("GET", f"{G}/messages/a1?format=full", body={"id": "a1", "labelIds": [], "payload": {"mimeType": "multipart/alternative", "headers": [], "parts": [
        {"mimeType": "text/html", "headers": [{"name": "Content-Type", "value": 'text/html; charset="ISO-8859-1"'}], "body": {"data": b64(b"<p>" + latin + b"</p>")}}]}})
    m = svc.get("google", "a1")
    assert m["text"] == "café" and "café" in m["html"] and m["body"] == "café"


def test_attachment_without_attachment_id_is_found_in_the_message(env):
    svc, http, *_ = env
    msg = {"id": "z", "labelIds": [], "payload": {"mimeType": "multipart/mixed", "headers": [], "parts": [
        {"mimeType": "text/plain", "body": {"data": b64("t")}}, {"mimeType": "text/plain", "filename": "n.txt", "partId": "1", "body": {"data": b64("note"), "size": 4}}]}}
    http.on("GET", f"{G}/messages/z?format=full", body=msg)
    assert svc.get("google", "z")["attachments"][0]["id"] == ""
    assert svc._gmail.attachment_bytes("z", "", "1") == b"note"
    with pytest.raises(MailError):
        svc._gmail.attachment_bytes("z", "", "9")


# ---------- actions
@pytest.mark.parametrize("method,args,add,remove", [
    ("mark_unread", (), ["UNREAD"], []), ("star", (), ["STARRED"], []), ("unstar", (), [], ["STARRED"]), ("mark_important", (), ["IMPORTANT"], []),
    ("archive", (), [], ["INBOX"]), ("move_to_inbox", (), ["INBOX"], []), ("report_spam", (), ["SPAM"], ["INBOX"]), ("not_spam", (), ["INBOX"], ["SPAM"]),
    ("add_label", ("Label_3",), ["Label_3"], []), ("remove_label", ("Label_3",), [], ["Label_3"])])
def test_single_message_actions_are_label_changes(env, method, args, add, remove):
    svc, http, *_ = env
    http.on("POST", f"{G}/messages/m1/modify", body={})
    getattr(svc, method)("google", "m1", *args)
    assert body_of(http.calls[-1]) == {"addLabelIds": add, "removeLabelIds": remove}


def test_mark_read_and_bulk_actions_use_batch_modify(env):
    svc, http, *_ = env
    http.on("POST", f"{G}/messages/batchModify", status=204)
    svc.mark_read("google", ["a", "b", "c"])
    assert body_of(http.calls[-1]) == {"ids": ["a", "b", "c"], "addLabelIds": [], "removeLabelIds": ["UNREAD"]}
    svc.archive("google", ["a", "b"])
    assert body_of(http.calls[-1])["removeLabelIds"] == ["INBOX"]
    svc.modify("google", [f"m{i}" for i in range(1001)][:1000], ["STARRED"])
    assert len(body_of(http.calls[-1])["ids"]) == 1000


@pytest.mark.parametrize("ids,add", [([], ["X"]), ("", ["X"]), (["a/b"], ["X"]), (["a"], ["bad label"]), (["a"], []), (["x"] * 1001, ["X"])])
def test_modify_validates(env, ids, add):
    svc, http, *_ = env
    with pytest.raises(MailError):
        svc.modify("google", ids, add)
    assert not http.calls


def test_trash_untrash_and_delete_forever(env):
    svc, http, *_ = env
    http.on("POST", f"{G}/messages/", body={})
    svc.trash("google", ["a", "b"])
    svc.untrash("google", "a")
    assert sorted(c["url"].rsplit("/", 2)[-2:][1] for c in http.calls) == ["trash", "trash", "untrash"]
    http.on("POST", f"{G}/messages/batchDelete", status=403, body={"error": {"message": "Insufficient Permission", "errors": [{"reason": "insufficientPermissions"}]}})
    with pytest.raises(MailError, match="sign in"):
        svc.delete_forever("google", ["a"])
    http.routes.pop()
    http.on("POST", f"{G}/messages/batchDelete", status=204)
    svc.delete_forever("google", ["a", "b"])
    assert body_of(http.calls[-1]) == {"ids": ["a", "b"]}


# ---------- errors, backoff, refresh
def test_rate_limits_back_off_exponentially_then_succeed(env):
    svc, http, sleeps, *_ = env
    answers = iter([(429, {}), (403, {"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}), (200, {"labels": []})])
    svc._http = lambda *a, **k: next(answers)
    assert svc.labels("google")
    assert sleeps == [1.0, 2.0]


def test_rate_limit_gives_up_with_a_friendly_message(env):
    svc, http, sleeps, *_ = env
    http.on("GET", f"{G}/labels", status=429, body={})
    with pytest.raises(MailError, match="busy") as e:
        svc.labels("google")
    assert sleeps == [1.0, 2.0, 4.0] and "429" not in str(e.value)


def test_server_errors_retry_reads_but_never_resend_a_mail(env):
    svc, http, sleeps, *_ = env
    http.on("GET", f"{G}/labels", status=503, body={})
    with pytest.raises(MailError, match="trouble"):
        svc.labels("google")
    assert len(sleeps) == 3
    sleeps.clear()
    http.on("POST", f"{G}/messages/send", status=503, body={})
    with pytest.raises(MailError, match="trouble"):
        svc.send("google", "a@x.com", "s", "b")
    assert sleeps == [] and len(http.sent("POST", "/messages/send")) == 1


@pytest.mark.parametrize("status,words", [(400, "wasn't accepted"), (403, "refused"), (404, "no longer exists"), (500, "trouble")])
def test_status_codes_become_sentences(env, status, words):
    svc, http, *_ = env
    http.on("GET", f"{G}/messages/m9?", status=status, body={"error": {"message": "internal detail"}})
    with pytest.raises(MailError, match=words) as e:
        svc.get("google", "m9")
    assert str(status) not in str(e.value) and "internal detail" not in str(e.value)


def test_rejected_token_is_refreshed_once_and_the_call_retried(env):
    svc, http, *_ = env
    http.on("POST", "https://oauth2.googleapis.com/token", body={"access_token": "fresh", "expires_in": 3600})
    codes = iter([401, 200])
    http.on("GET", f"{G}/labels", body={})
    inner = http.__call__
    def flaky(method, url, headers=None, form=None, body=None):
        if url.startswith(G) and next(codes, 200) == 401:
            return 401, {}
        return inner(method, url, headers=headers, form=form, body=body)
    svc._http = flaky
    svc.labels("google")
    assert http.calls[-1]["headers"]["Authorization"] == "Bearer fresh"


def test_outlook_only_features_are_refused_clearly(env):
    svc, http, *_ = env
    for call in (lambda: svc.labels("microsoft"), lambda: svc.archive("microsoft", "x"), lambda: svc.drafts("microsoft"), lambda: svc.thread("microsoft", "x"),
                 lambda: svc.compose_context("microsoft", "x", "reply")):
        with pytest.raises(MailError, match="Outlook"):
            call()
    with pytest.raises(MailError):
        svc.labels("yahoo")


# ---------- the real HTTP layer (urllib replaced: no network)
class _Opener:
    def __init__(self, outcome): self.outcome, self.seen = outcome, []
    def open(self, req, timeout=None):
        self.seen.append(req)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class _Resp:
    def __init__(self, status, raw): self.status, self._raw, self.limit = status, raw, None
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self, n=-1): self.limit = n; return self._raw


def test_default_http_guards_hosts_and_maps_failures(monkeypatch):
    import urllib.error
    import urllib.request
    from core.mail import default_http
    for bad in ("http://gmail.googleapis.com/x", "https://evil.example/x", "https://gmail.googleapis.com.evil.example/x"):
        with pytest.raises(MailError):
            default_http("GET", bad)
    resp = _Resp(200, b'{"a": 1}')
    op = _Opener(resp)
    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: op)
    assert default_http("POST", f"{G}/x", headers={"Authorization": "Bearer t"}, body=b"RAW", ) == (200, {"a": 1})
    assert op.seen[0].data == b"RAW" and op.seen[0].get_header("Content-type") is None
    assert default_http("POST", f"{G}/x", body='{"j": 1}')[0] == 200 and op.seen[1].get_header("Content-type") == "application/json"
    assert default_http("POST", "https://oauth2.googleapis.com/token", form={"a": "b"})[0] == 200 and op.seen[2].data == b"a=b"
    default_http("GET", f"{G}/messages/m/attachments/a")
    assert resp.limit == 40_000_000
    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: _Opener(_Resp(200, b"not json")))
    assert default_http("GET", f"{G}/x") == (200, {})
    err = urllib.error.HTTPError(f"{G}/x", 404, "nf", {}, __import__("io").BytesIO(b'{"error": "gone"}'))
    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: _Opener(err))
    assert default_http("GET", f"{G}/x") == (404, {"error": "gone"})
    monkeypatch.setattr(urllib.request, "build_opener", lambda *h: _Opener(urllib.error.URLError("down")))
    with pytest.raises(MailError, match="internet"):
        default_http("GET", f"{G}/x")
