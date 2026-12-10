import base64
import json

import pytest

from core.drive import Drive
from core.mail import MailService
from core.mail_oauth import MailError
from tests.test_drive import FakeHttp, Mem

GD, GU = "https://www.googleapis.com/drive/v3/files", "https://www.googleapis.com/upload/drive/v3/files"
DOCS, SH = "https://docs.googleapis.com/v1/documents", "https://sheets.googleapis.com/v4/spreadsheets"


@pytest.fixture
def env(tmp_path):
    secrets, http, fetched = Mem(), FakeHttp(), []
    mail = MailService(Mem(), secrets, http=http, now=lambda: 1000.0)
    secrets.set("mail_google_token", json.dumps({"access": "tok", "refresh": "r", "expires_at": 9999.0, "email": "me@example.com", "v": 2}))

    def fetch(url, headers=None):
        fetched.append((url, headers or {}))
        return b"data"

    return Drive(mail, fetch=fetch, downloads=tmp_path), http, fetched, tmp_path


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def last(http):
    return http.calls[-1]


def test_list_scopes_and_filters(env):
    d, http, *_ = env
    http.on("GET", GD + "?", body={"files": [{"id": "a", "name": "x", "mimeType": "image/png", "starred": True, "owners": [{"displayName": "Me"}], "parents": ["p"]}]})
    out = d.files("google", scope="starred", kind="images", order="size")
    assert out["files"][0]["starred"] and out["files"][0]["owner"] == "Me" and out["files"][0]["parent"] == "p"
    url = last(http)["url"]
    assert "starred%3Dtrue" in url and "image%2F" in url and "quotaBytesUsed+desc" in url
    d.files("google", scope="trash")
    assert "trashed%3Dtrue" in last(http)["url"]
    d.files("google", scope="shared")
    assert "sharedWithMe%3Dtrue" in last(http)["url"]
    d.files("google", scope="recent")
    assert "recency+desc" in last(http)["url"]
    d.files("google")
    assert "%27root%27+in+parents" in last(http)["url"]
    with pytest.raises(MailError):
        d.files("google", scope="bogus")


def test_create_rename_star_trash_restore(env):
    d, http, *_ = env
    http.on("POST", GD + "?", body={"id": "n1", "name": "Plans", "mimeType": "application/vnd.google-apps.folder"})
    assert d.ops.create("folder", " Plans ", "p1")["isFolder"]
    assert json.loads(last(http)["body"]) == {"name": "Plans", "mimeType": "application/vnd.google-apps.folder", "parents": ["p1"]}
    http.on("PATCH", GD + "/n1?", body={"id": "n1", "name": "B", "starred": True})
    d.ops.rename("n1", "B")
    assert json.loads(last(http)["body"]) == {"name": "B"}
    assert d.ops.star("n1", True)["starred"]
    d.ops.trash("n1")
    assert json.loads(last(http)["body"]) == {"trashed": True}
    d.ops.restore("n1")
    assert json.loads(last(http)["body"]) == {"trashed": False}
    for bad in (lambda: d.ops.create("video", "x"), lambda: d.ops.create("doc", "  "), lambda: d.ops.rename("../x", "a")):
        with pytest.raises(MailError):
            bad()


def test_move_swaps_parents_and_refuses_self(env):
    d, http, *_ = env
    http.on("GET", GD + "/f1?", body={"parents": ["old"]})
    http.on("PATCH", GD + "/f1?", body={"id": "f1", "name": "x"})
    d.ops.move("f1", "new")
    assert "addParents=new" in last(http)["url"] and "removeParents=old" in last(http)["url"]
    d.ops.move("f1", "")
    assert "addParents=root" in last(http)["url"]
    with pytest.raises(MailError):
        d.ops.move("f1", "f1")


def test_copy_trash_delete(env):
    d, http, *_ = env
    http.on("POST", GD + "/f1/copy?", body={"id": "c1", "name": "Copy of x"})
    assert d.ops.copy("f1", "Copy of x")["id"] == "c1"
    http.on("DELETE", GD + "/trash", body={})
    d.ops.empty_trash()
    assert last(http)["method"] == "DELETE" and last(http)["url"].endswith("/trash")
    http.on("DELETE", GD + "/f1", body={})
    d.ops.delete_forever("f1")


def test_get_details_resolves_location(env):
    d, http, *_ = env
    http.on("GET", GD + "/f1?", body={"id": "f1", "name": "Plan", "mimeType": "application/vnd.google-apps.document", "parents": ["p1"],
                                       "owners": [{"displayName": "Me"}], "createdTime": "2026-01-01T00:00:00Z"})
    http.on("GET", GD + "/p1?", body={"id": "p1", "name": "Work"})
    out = d.ops.get("f1")
    assert out["location"] == "Work" and out["owner"] == "Me" and out["exports"] == ["pdf", "docx", "txt"]


def test_upload_chunks_then_creates(env):
    d, http, *_ = env
    http.on("POST", GU + "?", body={"id": "u1", "name": "a.txt", "mimeType": "text/plain"})
    base = {"uploadId": "abcdefgh1", "total": 2, "name": "a.txt", "mime": "text/plain", "parent": "p1"}
    assert d.ops.upload({**base, "index": 1, "data": b64(b"world")}) == {"done": False, "received": 1}
    assert not http.calls
    out = d.ops.upload({**base, "index": 0, "data": b64(b"hello ")})
    assert out["done"] and out["file"]["id"] == "u1"
    call = last(http)
    assert b"hello world" in call["body"] and b'"parents": ["p1"]' in call["body"] and call["headers"]["Content-Type"].startswith("multipart/related")


def test_upload_limits(env):
    d, http, *_ = env
    base = {"uploadId": "abcdefgh2", "total": 8, "name": "big.bin"}
    chunk = b64(b"x" * (3 * 1024 * 1024))
    with pytest.raises(MailError, match="20 MB"):
        for i in range(8):
            d.ops.upload({**base, "index": i, "data": chunk})
    for bad in ({"uploadId": "x"}, {"uploadId": "abcdefgh3", "index": 5, "total": 2, "name": "a", "data": "QQ=="},
                {"uploadId": "abcdefgh3", "index": 0, "total": 1, "name": "a", "data": "%%%"}, {"uploadId": "abcdefgh3", "index": 0, "total": 1, "name": "", "data": "QQ=="}):
        with pytest.raises(MailError):
            d.ops.upload(bad)
    assert not http.calls


def test_permissions_and_share(env):
    d, http, *_ = env
    http.on("GET", GD + "/f1/permissions?", body={"permissions": [{"id": "1", "type": "user", "role": "writer", "emailAddress": "me@x.com"},
                                                                  {"id": "anyoneWithLink", "type": "anyone", "role": "reader"}]})
    http.on("GET", GD + "/f1?", body={"webViewLink": "https://docs.google.com/x"})
    out = d.ops.permissions("f1")
    assert out["general"] == "anyone" and out["people"][0]["email"] == "me@x.com" and out["link"].startswith("https://")
    http.on("POST", GD + "/f1/permissions?", body={"id": "2", "type": "user", "role": "commenter", "emailAddress": "a@b.co"})
    d.ops.share("f1", "a@b.co", "commenter")
    assert json.loads(last(http)["body"]) == {"type": "user", "role": "commenter", "emailAddress": "a@b.co"}
    for bad in ("nope", "a@b", "a b@c.com"):
        with pytest.raises(MailError):
            d.ops.share("f1", bad)


def test_set_access_removes_or_adds_link_permission(env):
    d, http, *_ = env
    http.on("GET", GD + "/f1/permissions?", body={"permissions": [{"id": "anyoneWithLink", "type": "anyone"}]})
    http.on("DELETE", GD + "/f1/permissions/anyoneWithLink", body={})
    assert d.ops.set_access("f1", "restricted")["general"] == "restricted" and last(http)["method"] == "DELETE"
    http.routes.clear()
    http.on("GET", GD + "/f1/permissions?", body={"permissions": []})
    http.on("POST", GD + "/f1/permissions?", body={})
    d.ops.set_access("f1", "anyone", "writer")
    assert json.loads(last(http)["body"]) == {"type": "anyone", "role": "writer"}


def test_export_formats(env):
    d, http, fetched, tmp = env
    http.on("GET", GD + "/d1?", body={"name": "Plan", "mimeType": "application/vnd.google-apps.document"})
    assert d.export("d1", "docx").name == "Plan.docx" and "wordprocessingml" in fetched[0][0]
    with pytest.raises(MailError):
        d.export("d1", "csv")
    http.on("GET", GD + "/s1?", body={"name": "Budget", "mimeType": "application/vnd.google-apps.spreadsheet"})
    http.on("GET", SH + "/s1/values/", body={"values": [["a", "b,c"], ["1", "2"]]})
    path = d.export("s1", "csv", "Sheet1!A1:B2")
    assert path.read_bytes() == b'a,"b,c"\r\n1,2\r\n'


# ---- docs
def test_doc_read_structured(env):
    d, http, *_ = env
    http.on("GET", DOCS + "/d1", body={"title": "T", "lists": {"L1": {"listProperties": {"nestingLevels": [{"glyphType": "DECIMAL"}]}}}, "body": {"content": [
        {"endIndex": 1, "sectionBreak": {}},
        {"endIndex": 10, "paragraph": {"paragraphStyle": {"namedStyleType": "HEADING_2"}, "elements": [{"textRun": {"content": "Intro\n"}}]}},
        {"endIndex": 30, "paragraph": {"elements": [{"textRun": {"content": "bold", "textStyle": {"bold": True}}}, {"textRun": {"content": " plain\n"}}]}},
        {"endIndex": 40, "paragraph": {"bullet": {"listId": "L1"}, "elements": [{"textRun": {"content": "one\n"}}]}},
        {"endIndex": 50, "paragraph": {"bullet": {"listId": "none"}, "elements": [{"textRun": {"content": "dot\n"}}]}},
        {"endIndex": 60, "paragraph": {"elements": [{"textRun": {"content": "\n"}}]}}]}})
    out = d.docs.read("d1")
    assert [b["type"] for b in out["blocks"]] == ["h2", "p", "ol", "ul"]
    assert out["blocks"][1]["runs"][0]["b"] and out["words"] == 5 and out["end"] == 60


def test_doc_edit_heading_replace_append(env):
    d, http, *_ = env
    http.on("GET", DOCS + "/d1?", body={"body": {"content": [{"endIndex": 20}]}})
    http.on("POST", DOCS + "/d1:batchUpdate", body={"replies": [{"replaceAllText": {"occurrencesChanged": 3}}]})
    d.docs.edit("d1", "heading", {"text": "Title", "level": 2})
    reqs = json.loads(last(http)["body"])["requests"]
    assert reqs[0]["insertText"] == {"location": {"index": 19}, "text": "\nTitle\n"}
    assert reqs[1]["updateParagraphStyle"]["range"] == {"startIndex": 20, "endIndex": 26}
    assert reqs[1]["updateParagraphStyle"]["paragraphStyle"]["namedStyleType"] == "HEADING_2"
    assert d.docs.edit("d1", "replace", {"find": "a", "replace": "b"}) == {"changed": 3}
    d.docs.edit("d1", "append", {"text": "more"})
    assert json.loads(last(http)["body"])["requests"][0]["insertText"]["text"] == "\nmore"
    for action, p in (("heading", {"text": "x", "level": 9}), ("replace", {"find": ""}), ("append", {"text": " "}), ("zap", {})):
        with pytest.raises(MailError):
            d.docs.edit("d1", action, p)


def test_doc_and_sheet_create(env):
    d, http, *_ = env
    http.on("POST", DOCS, body={"documentId": "d9", "title": "Notes"})
    assert d.docs.create("Notes") == {"id": "d9", "name": "Notes"}
    http.on("POST", SH, body={"spreadsheetId": "s9", "properties": {"title": "Sheet"}})
    assert d.sheets.create("Sheet")["id"] == "s9"


# ---- sheets
def test_sheet_meta_tabs_and_dimensions(env):
    d, http, *_ = env
    http.on("GET", SH + "/s1?", body={"properties": {"title": "B"}, "sheets": [{"properties": {"sheetId": 0, "title": "Sheet1", "gridProperties": {"rowCount": 100, "columnCount": 26}}}]})
    assert d.sheets.meta("s1") == {"title": "B", "tabs": [{"id": 0, "title": "Sheet1", "rows": 100, "cols": 26}]}
    http.on("POST", SH + "/s1:batchUpdate", body={"replies": [{"addSheet": {"properties": {"sheetId": 7, "title": "New"}}}]})
    assert d.sheets.add_tab("s1", "New") == {"id": 7, "title": "New"}
    d.sheets.delete_tab("s1", 7)
    assert json.loads(last(http)["body"]) == {"requests": [{"deleteSheet": {"sheetId": 7}}]}
    d.sheets.add_dimension("s1", 0, "ROWS", 5)
    assert json.loads(last(http)["body"])["requests"][0]["appendDimension"] == {"sheetId": 0, "dimension": "ROWS", "length": 5}
    d.sheets.rename_tab("s1", 0, "Data")
    for bad in (lambda: d.sheets.add_tab("s1", "a/b"), lambda: d.sheets.delete_tab("s1", "x"), lambda: d.sheets.add_dimension("s1", 0, "DIAG", 1),
                lambda: d.sheets.add_dimension("s1", 0, "ROWS", 5000)):
        with pytest.raises(MailError):
            bad()


def test_sheet_formulas_and_append(env):
    d, http, *_ = env
    http.on("GET", SH + "/s1/values/", body={"values": [["=SUM(A1:A2)"]]})
    assert d.sheets.read("s1", "Sheet1!B1", formulas=True) == [["=SUM(A1:A2)"]] and "valueRenderOption=FORMULA" in last(http)["url"]
    http.on("POST", SH + "/s1/values/", body={})
    d.sheets.append("s1", "Sheet1", [["a", "1"]])
    assert "append" in last(http)["url"] and "INSERT_ROWS" in last(http)["url"]


def test_api_registration():
    from core.drive_api import reg_drive_extras
    seen = {}
    d = type("D", (), {"ops": 1, "docs": 1, "sheets": 1})()
    reg_drive_extras(lambda name, fn: seen.update({name: fn}), d, lambda p, k, default=None: p.get(k, default))
    for name in ("files.get", "files.upload", "files.share", "files.emptyTrash", "docs.read", "docs.edit", "sheets.meta", "sheets.addTab", "sheets.append"):
        assert name in seen
    from core.mail_oauth import MailError
    with pytest.raises(MailError):
        seen["files.get"]({"provider": "microsoft", "id": "x"})
