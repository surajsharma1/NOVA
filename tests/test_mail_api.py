import json

import pytest

from core.api import build_dispatcher
from core.db import Database
from mailfake import b64, make_service, meta_msg

G = "https://gmail.googleapis.com/gmail/v1/users/me"


@pytest.fixture
def api(tmp_path):
    svc, http, _, opened, _ = make_service(tmp_path / "dl")
    d = build_dispatcher(Database(tmp_path / "n.db"), mail=svc, secrets=svc._secrets)
    return d, http, opened


@pytest.mark.parametrize("method,payload", [
    ("mail.modify", {"provider": "google", "ids": "m1", "add": ["STARRED"]}),
    ("mail.modify", {"provider": "google", "ids": [1], "add": ["STARRED"]}),
    ("mail.modify", {"provider": "google", "ids": ["m1"], "add": "STARRED"}),
    ("mail.action", {"provider": "google", "action": "explode", "ids": ["m1"]}),
    ("mail.action", {"provider": "google", "action": "archive", "ids": ["a/b"]}),
    ("mail.send", {"provider": "google", "draft": "nope"}),
    ("mail.send", {"provider": "google", "draft": {"to": "bad", "subject": "s"}}),
    ("mail.draftSave", {"provider": "google"}),
    ("mail.thread", {"provider": "google", "id": "../x"}),
    ("mail.search", {"provider": "google", "label": "a b"}),
    ("mail.search", {"provider": "yahoo"}),
    ("mail.context", {"provider": "google", "id": "m1", "mode": "bogus"}),
    ("mail.openLink", {"url": "javascript:alert(1)"}),
    ("mail.openSaved", {"path": "/etc/passwd"}),
    ("mail.labelCreate", {"provider": "google", "name": ""}),
    ("mail.labelDelete", {"provider": "google", "id": "INBOX"}),
    ("mail.attachment", {"provider": "google", "id": "m1", "attachmentId": "a b", "filename": "x"}),
])
def test_bad_input_is_a_friendly_error_before_any_network_call(api, method, payload):
    d, http, _ = api
    r = d.call(method, payload)
    assert r["ok"] is False and r["error"] and "Something went wrong" not in r["error"]
    assert not http.calls


def test_action_modify_and_labels_reach_gmail(api):
    d, http, _ = api
    http.on("POST", f"{G}/messages/batchModify", status=204)
    http.on("POST", f"{G}/messages/m1/modify", body={})
    assert d.call("mail.action", {"provider": "google", "action": "archive", "ids": ["m1", "m2"]})["ok"]
    assert json.loads(http.calls[-1]["body"])["removeLabelIds"] == ["INBOX"]
    assert d.call("mail.action", {"provider": "google", "action": "star", "ids": ["m1"]})["ok"]
    assert d.call("mail.markRead", {"provider": "google", "id": "m1"})["ok"]
    assert json.loads(http.calls[-1]["body"]) == {"addLabelIds": [], "removeLabelIds": ["UNREAD"]}
    assert d.call("mail.modify", {"provider": "google", "ids": ["m1"], "add": ["Label_1"]})["ok"]
    http.on("GET", f"{G}/labels", body={"labels": []})
    assert d.call("mail.labels", {"provider": "google"})["data"][0]["id"] == "INBOX"


def test_search_thread_send_draft_and_signature(api, tmp_path):
    d, http, opened = api
    http.on("GET", f"{G}/threads?", body={"threads": [{"id": "t1"}]})
    http.on("GET", f"{G}/threads/t1?format=metadata", body={"id": "t1", "messages": [meta_msg("m1", "t1", ["INBOX"], 1)]})
    assert d.call("mail.search", {"provider": "google", "label": "INBOX", "query": "is:unread"})["data"]["threads"][0]["id"] == "t1"
    http.on("GET", f"{G}/threads/t1?format=full", body={"id": "t1", "messages": [{**meta_msg("m1", "t1", [], 1), "payload": {"mimeType": "text/plain", "headers": [], "body": {"data": b64("hi")}}}]})
    assert d.call("mail.thread", {"provider": "google", "id": "t1"})["data"]["messages"][0]["text"] == "hi"
    http.on("POST", f"{G}/messages/send", body={"id": "s1", "threadId": "t1"})
    assert d.call("mail.send", {"provider": "google", "draft": {"to": "a@x.com", "subject": "s", "body": "b"}})["data"]["id"] == "s1"
    assert d.call("mail.send", {"provider": "google", "to": "a@x.com", "subject": "s", "body": "b"})["ok"]
    http.on("POST", f"{G}/drafts", body={"id": "d1", "message": {"id": "dm"}})
    assert d.call("mail.draftSave", {"provider": "google", "draft": {"subject": "x"}})["data"]["draftId"] == "d1"
    assert d.call("mail.setSignature", {"signature": "-- Ann"})["data"] == {"signature": "-- Ann"}
    assert d.call("mail.signature", {})["data"]["signature"] == "-- Ann"
    http.on("GET", f"{G}/messages/m1/attachments/AT", body={"data": b64(b"x")})
    saved = d.call("mail.attachment", {"provider": "google", "id": "m1", "attachmentId": "AT", "filename": "a.txt"})["data"]
    assert d.call("mail.openSaved", {"path": saved["path"]})["ok"] and opened == [saved["path"]]
    assert d.call("mail.openLink", {"url": "https://example.com"})["ok"]
