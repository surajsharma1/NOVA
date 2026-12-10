import json

import pytest

from core.drive import Drive, safe_name
from core.mail import MailService
from core.mail_oauth import MailError


class Mem:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k, "")
    def set(self, k, v): self.d[k] = v
    def delete(self, k): self.d.pop(k, None)


class FakeHttp:
    def __init__(self): self.routes, self.calls = [], []
    def on(self, method, prefix, status=200, body=None):
        self.routes.append((method, prefix, status, {} if body is None else body))
    def __call__(self, method, url, headers=None, form=None, body=None):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "body": body})
        for m, prefix, status, resp in self.routes:
            if m == method and url.startswith(prefix):
                return status, resp
        raise AssertionError(f"unexpected {method} {url}")


@pytest.fixture
def env(tmp_path):
    secrets, http, fetched = Mem(), FakeHttp(), []
    mail = MailService(Mem(), secrets, http=http, now=lambda: 1000.0)
    for n in ("google", "microsoft"):
        secrets.set(f"mail_{n}_token", json.dumps({"access": "tok", "refresh": "r", "expires_at": 9999.0, "email": "me@example.com", "v": 2}))

    def fetch(url, headers=None):
        fetched.append((url, headers or {}))
        return b"file-bytes"

    return Drive(mail, fetch=fetch, downloads=tmp_path), http, fetched, tmp_path


GD, MS = "https://www.googleapis.com/drive/v3/files", "https://graph.microsoft.com/v1.0"


def test_google_files_list_normalises_and_quotes_the_query(env):
    d, http, *_ = env
    http.on("GET", GD + "?", body={"files": [
        {"id": "f1", "name": "Plan", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-11-20T10:00:00Z", "webViewLink": "https://docs.google.com/x"},
        {"id": "f2", "name": "Pics", "mimeType": "application/vnd.google-apps.folder", "modifiedTime": "2026-11-19T10:00:00Z"},
        {"id": "f3", "name": "a.pdf", "mimeType": "application/pdf", "size": "2048", "modifiedTime": "2026-11-18T10:00:00Z"}], "nextPageToken": "n2"})
    out = d.files("google", query="it's", folder="")
    assert [(f["id"], f["kind"]) for f in out["files"]] == [("f1", "doc"), ("f2", "folder"), ("f3", "file")]
    assert out["files"][2]["size"] == 2048 and out["next"] == "n2"
    url = http.calls[0]["url"]
    assert "name+contains+%27it%5C%27s%27" in url or "name%20contains%20%27it%5C%27s%27" in url
    assert "trashed%3Dfalse" in url or "trashed%3Dfalse".replace("%3D", "=") in url


def test_google_folder_and_kind_filters(env):
    d, http, *_ = env
    http.on("GET", GD + "?", body={"files": []})
    d.files("google", folder="abc123")
    assert "abc123" in http.calls[-1]["url"] and "in+parents" in http.calls[-1]["url"].replace("%20", "+")
    d.files("google", kind="sheets")
    assert "spreadsheet" in http.calls[-1]["url"]


def test_microsoft_files_root_folder_and_search(env):
    d, http, *_ = env
    http.on("GET", MS + "/me/drive/root/children?", body={"value": [
        {"id": "i1", "name": "Docs", "folder": {}, "lastModifiedDateTime": "2026-11-01T00:00:00Z"},
        {"id": "i2", "name": "cv.docx", "size": 10, "file": {"mimeType": "x"}, "lastModifiedDateTime": "2026-11-02T00:00:00Z", "webUrl": "https://1drv.ms/x"}],
        "@odata.nextLink": MS + "/me/drive/next?x=1"})
    out = d.files("microsoft")
    assert [(f["kind"], f["name"]) for f in out["files"]] == [("folder", "Docs"), ("file", "cv.docx")] and out["next"].startswith(MS)
    http.on("GET", MS + "/me/drive/items/i1/children?", body={"value": []})
    d.files("microsoft", folder="i1")
    http.on("GET", MS + "/me/drive/root/search(q=", body={"value": []})
    d.files("microsoft", query="it's")
    assert "it''s" in http.calls[-1]["url"]


def test_download_google_file_saves_safely_with_the_token(env):
    d, http, fetched, tmp = env
    http.on("GET", GD + "/f3?", body={"name": "../../evil.sh", "mimeType": "application/pdf", "size": "10"})
    path = d.download("google", "f3")
    assert path.parent == tmp and path.name.endswith(".download") and path.read_bytes() == b"file-bytes"
    assert fetched[0][0].endswith("/f3?alt=media") and fetched[0][1]["Authorization"] == "Bearer tok"
    again = d.download("google", "f3")
    assert again != path                                           # never overwrites an existing file


def test_download_exports_google_docs_as_pdf(env):
    d, http, fetched, _ = env
    http.on("GET", GD + "/f1?", body={"name": "Plan", "mimeType": "application/vnd.google-apps.document"})
    path = d.download("google", "f1")
    assert path.name == "Plan.pdf" and "/f1/export?mimeType=application%2Fpdf" in fetched[0][0]


def test_download_refuses_huge_files_and_folders(env):
    d, http, *_ = env
    http.on("GET", GD + "/big?", body={"name": "x.iso", "mimeType": "application/x-iso", "size": str(10 * 1024 ** 3)})
    with pytest.raises(MailError, match="too large"):
        d.download("google", "big")
    http.on("GET", GD + "/dir?", body={"name": "Pics", "mimeType": "application/vnd.google-apps.folder"})
    with pytest.raises(MailError, match="folder"):
        d.download("google", "dir")


def test_download_microsoft_uses_the_signed_link_without_the_token(env):
    d, http, fetched, _ = env
    http.on("GET", MS + "/me/drive/items/i2?", body={"name": "cv.docx", "size": 10, "@microsoft.graph.downloadUrl": "https://contoso-my.sharepoint.com/dl?x=1"})
    d.download("microsoft", "i2")
    assert fetched[0] == ("https://contoso-my.sharepoint.com/dl?x=1", {})


@pytest.mark.parametrize("url", ["http://contoso.sharepoint.com/x", "https://evil.example.com/x", "https://sharepoint.com.evil.io/x", "file:///etc/passwd"])
def test_download_refuses_links_to_unknown_hosts(env, url):
    d, http, fetched, _ = env
    http.on("GET", MS + "/me/drive/items/i3?", body={"name": "a", "size": 1, "@microsoft.graph.downloadUrl": url})
    with pytest.raises(MailError):
        d.download("microsoft", "i3")
    assert not fetched


def test_safe_name():
    assert safe_name("../../a/b.txt") == "b.txt" and safe_name("") == "download" and safe_name(".hidden") == "hidden"
    assert safe_name("run.sh").endswith(".download") and safe_name("x" * 400).__len__() <= 120


# ---------- Docs and Sheets (Google) ----------
def test_read_a_google_doc_as_plain_text(env):
    d, http, *_ = env
    http.on("GET", "https://docs.googleapis.com/v1/documents/d1", body={"title": "Notes", "body": {"content": [
        {"paragraph": {"elements": [{"textRun": {"content": "Hello "}}, {"textRun": {"content": "world\n"}}]}},
        {"sectionBreak": {}}, {"paragraph": {"elements": [{"textRun": {"content": "Second line\n"}}]}}]}})
    assert d.doc_read("d1") == {"title": "Notes", "text": "Hello world\nSecond line"}


def test_append_to_a_doc(env):
    d, http, *_ = env
    http.on("POST", "https://docs.googleapis.com/v1/documents/d1:batchUpdate", body={})
    d.doc_append("d1", "More text")
    assert json.loads(http.calls[-1]["body"]) == {"requests": [{"insertText": {"endOfSegmentLocation": {}, "text": "\nMore text"}}]}
    with pytest.raises(MailError):
        d.doc_append("d1", "")


def test_sheet_read_and_write(env):
    d, http, *_ = env
    http.on("GET", "https://sheets.googleapis.com/v4/spreadsheets/s1/values/Sheet1%21A1%3AB2", body={"values": [["a", "b"], ["1"]]})
    assert d.sheet_read("s1", "Sheet1!A1:B2") == [["a", "b"], ["1", ""]]            # short rows are padded
    http.on("PUT", "https://sheets.googleapis.com/v4/spreadsheets/s1/values/Sheet1%21A1%3AB1?valueInputOption=USER_ENTERED", body={})
    d.sheet_write("s1", "Sheet1!A1:B1", [["x", "y"]])
    assert json.loads(http.calls[-1]["body"]) == {"range": "Sheet1!A1:B1", "majorDimension": "ROWS", "values": [["x", "y"]]}


@pytest.mark.parametrize("rng", ["", "A1;DROP", "../x", "a" * 200])
def test_sheet_ranges_are_checked(env, rng):
    d, http, *_ = env
    with pytest.raises(MailError):
        d.sheet_read("s1", rng)
    assert not http.calls


def test_sheet_values_are_limited(env):
    d, http, *_ = env
    with pytest.raises(MailError):
        d.sheet_write("s1", "A1", [["x" * 6000]])
    with pytest.raises(MailError):
        d.sheet_write("s1", "A1", "not a grid")
    assert not http.calls


def test_a_name_race_retries_instead_of_failing(env, monkeypatch):
    d, http, fetched, tmp = env
    http.on("GET", GD + "/f3?", body={"name": "a.pdf", "mimeType": "application/pdf", "size": "10"})
    from core import drive
    real, calls = drive.unique_path, []

    def racy(folder, name):
        calls.append(1)
        if len(calls) == 1:
            (folder / name).write_bytes(b"someone else got here first")
        return real(folder, name) if len(calls) > 1 else folder / name

    monkeypatch.setattr(drive, "unique_path", racy)
    path = d.download("google", "f3")
    assert path.name == "a (1).pdf" and path.read_bytes() == b"file-bytes" and (tmp / "a.pdf").read_bytes().startswith(b"someone")
