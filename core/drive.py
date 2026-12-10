"""Files (Google Drive, OneDrive), Google Docs and Google Sheets through the official APIs. Downloads land in ~/Downloads under a safe, never-overwriting name;
the only hosts a download may come from are Google's API and Microsoft's own file-delivery domains."""
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from core.drive_docs import DocsOps
from core.drive_ops import EXPORT_BY_KIND, EXPORTS, ITEM_FIELDS, DriveOps, clean_name, drive_file
from core.drive_sheets import SheetsOps, check_range, csv_text
from core.mail import NoRedirect
from core.mail_oauth import MailError, provider
from core.workspace import GRAPH, check_id, qs

GDRIVE = "https://www.googleapis.com/drive/v3/files"
GDOCS = "https://docs.googleapis.com/v1/documents"
GSHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
PAGE = 50
MAX_DOWNLOAD = 200 * 1024 * 1024
MAX_DOC_TEXT, MAX_ROWS, MAX_COLS, MAX_CELL = 50_000, 200, 50, 5000
BLOCKED = (".exe", ".msi", ".bat", ".cmd", ".scr", ".com", ".dll", ".sh", ".desktop", ".jar")
MS_DOWNLOAD_HOSTS = ("sharepoint.com", "1drv.com", "onedrive.com", "onedrive.live.com", "microsoftpersonalcontent.com")
_G = "application/vnd.google-apps."
KINDS = {_G + "folder": "folder", _G + "document": "doc", _G + "spreadsheet": "sheet", _G + "presentation": "slides"}
EXPORT = {"doc": ("application/pdf", ".pdf"), "slides": ("application/pdf", ".pdf"),
          "sheet": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx")}
TYPE_Q = {"docs": f"mimeType='{_G}document'", "sheets": f"mimeType='{_G}spreadsheet'", "slides": f"mimeType='{_G}presentation'",
          "pdf": "mimeType='application/pdf'", "images": "mimeType contains 'image/'", "folders": f"mimeType='{_G}folder'"}
SCOPES = ("mydrive", "shared", "recent", "starred", "trash")
ORDER = {"name": "name", "modified": "modifiedTime desc", "size": "quotaBytesUsed desc"}


def safe_name(name: str) -> str:
    """A file name that cannot escape the downloads folder or hide an executable."""
    name = os.path.basename(str(name or "").replace("\\", "/")).strip().lstrip(".") or "download"
    name = re.sub(r"[^\w.\- ()]", "_", name)[:120]
    return name + ".download" if name.lower().endswith(BLOCKED) else name


def unique_path(folder: Path, name: str) -> Path:
    target, n = folder / name, 1
    stem, dot, ext = name.rpartition(".")
    while target.exists():
        target = folder / (f"{stem} ({n}).{ext}" if dot else f"{name} ({n})")
        n += 1
    return target


def trusted_download(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == s or host.endswith("." + s) for s in MS_DOWNLOAD_HOSTS)


def default_fetch(url: str, headers=None) -> bytes:
    host = (urlsplit(url).hostname or "").lower()
    if urlsplit(url).scheme != "https" or not (host == "www.googleapis.com" or trusted_download(url)):
        raise MailError("That download address is not allowed")
    try:
        with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, headers=dict(headers or {})), timeout=60) as r:    # noqa: S310 - https + allow-listed hosts
            data = r.read(MAX_DOWNLOAD + 1)
    except urllib.error.HTTPError as e:
        raise MailError(f"The download failed ({e.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise MailError("Couldn't reach the server. Check your internet connection.") from None
    if len(data) > MAX_DOWNLOAD:
        raise MailError("That file is too large to download here")
    return data


class Drive:
    def __init__(self, mail, fetch=default_fetch, downloads=None):
        self._m, self._fetch = mail, fetch
        self._downloads = Path(downloads) if downloads else Path.home() / "Downloads"
        self.ops = DriveOps(self._gcall)
        self.docs = DocsOps(self._gcall)
        self.sheets = SheetsOps(self._gcall)

    def _gcall(self, method, url, body=None, headers=None, raw=None, idempotent=None) -> dict:
        """A Google call; the extra options (raw bytes for uploads) go to the service's private caller."""
        if raw is None and idempotent is None:
            return self._call("google", method, url, body, headers)
        provider("google")
        return self._m._call("google", method, url, body, headers, raw=raw, idempotent=idempotent)   # noqa: SLF001 - request() has no raw-body option

    def _call(self, name, method, url, body=None, headers=None) -> dict:
        provider(name)
        return self._m.request(name, method, url, body, headers)

    # ---- browsing
    def files(self, name: str, query: str = "", folder: str = "", page: str = "", kind: str = "", scope: str = "mydrive", order: str = "") -> dict:
        query = " ".join(str(query or "").split())[:200]
        if name == "google":
            if scope not in SCOPES:
                raise MailError("That section isn't valid")
            parts = ["trashed=true" if scope == "trash" else "trashed=false"]
            if kind in TYPE_Q:
                parts.append(TYPE_Q[kind])
            if query:
                parts.append("name contains '" + query.replace("\\", "\\\\").replace("'", "\\'") + "'")
            if scope == "shared":
                parts.append("sharedWithMe=true")
            elif scope == "starred":
                parts.append("starred=true")
            elif scope == "mydrive" and not query and not kind:
                parts.append(f"'{check_id(folder) if folder else 'root'}' in parents")
            elif scope == "mydrive" and folder and not query:
                parts.append(f"'{check_id(folder)}' in parents")
            if scope == "recent":
                parts.append(f"mimeType!='{_G}folder'")
            sort = "recency desc" if scope == "recent" and order not in ORDER else ORDER.get(order, "modifiedTime desc")
            params = {"q": " and ".join(parts), "pageSize": PAGE, "orderBy": ("folder," if scope == "mydrive" and not query else "") + sort,
                      "fields": f"nextPageToken,files({ITEM_FIELDS})", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if page:
                params["pageToken"] = str(page)[:500]
            data = self._call(name, "GET", f"{GDRIVE}?{urlencode(params)}")
            return {"files": [drive_file(f) for f in data.get("files", [])], "next": data.get("nextPageToken", "")}
        select = qs({"$top": PAGE, "$select": "id,name,size,folder,file,lastModifiedDateTime,webUrl"})
        if page:
            if not page.startswith(GRAPH + "/"):
                raise MailError("That page isn't valid")
            url = page
        elif query:
            url = f"{GRAPH}/me/drive/root/search(q='{quote(query.replace(chr(39), chr(39) * 2), safe=chr(39))}')?{select}"
        else:
            url = f"{GRAPH}/me/drive/" + (f"items/{check_id(folder)}" if folder else "root") + f"/children?{select}"
        data = self._call(name, "GET", url)
        return {"files": [self._ms_file(f) for f in data.get("value", [])], "next": data.get("@odata.nextLink", "")}

    @staticmethod
    def _ms_file(f: dict) -> dict:
        kind = "folder" if "folder" in f else "file"
        return {"id": f.get("id", ""), "name": f.get("name", ""), "kind": kind, "isFolder": kind == "folder", "modified": f.get("lastModifiedDateTime", ""),
                "size": int(f.get("size") or 0), "link": f.get("webUrl", "")}

    # ---- download
    def download(self, name: str, file_id: str) -> Path:
        fid = check_id(file_id)
        if name == "google":
            meta = self._call(name, "GET", f"{GDRIVE}/{fid}?" + urlencode({"fields": "name,mimeType,size"}))
            kind = KINDS.get(meta.get("mimeType", ""), "file")
            self._check_downloadable(kind, meta.get("size"))
            filename, headers = meta.get("name", ""), {"Authorization": f"Bearer {self._m.token(name)}"}
            if kind in EXPORT:
                mime, ext = EXPORT[kind]
                url, filename = f"{GDRIVE}/{fid}/export?" + urlencode({"mimeType": mime}), filename + ext
            else:
                url = f"{GDRIVE}/{fid}?alt=media"
        else:
            meta = self._call(name, "GET", f"{GRAPH}/me/drive/items/{fid}?" + qs({"$select": "name,size,folder,@microsoft.graph.downloadUrl"}))
            self._check_downloadable("folder" if "folder" in meta else "file", meta.get("size"))
            url, filename, headers = meta.get("@microsoft.graph.downloadUrl", ""), meta.get("name", ""), {}
            if not trusted_download(url):
                raise MailError("That file can't be downloaded from here")
        return self._save(filename, self._fetch(url, headers))

    def _save(self, filename: str, data: bytes) -> Path:
        self._downloads.mkdir(parents=True, exist_ok=True)
        for _ in range(5):                                           # another download may claim the name between the check and the create
            path = unique_path(self._downloads, safe_name(filename))
            try:
                with open(path, "xb") as f:
                    f.write(data)
                return path
            except FileExistsError:
                continue
            except OSError:
                path.unlink(missing_ok=True)                         # never leave half a file behind
                raise MailError("I couldn't save the file") from None
        raise MailError("I couldn't save the file")

    def export(self, file_id: str, fmt: str, tab: str = "") -> Path:
        """Save a Google Doc / Sheet / Slides file in another format (pdf, docx, txt, xlsx, csv, pptx)."""
        fid = check_id(file_id)
        meta = self._call("google", "GET", f"{GDRIVE}/{fid}?" + urlencode({"fields": "name,mimeType"}))
        kind = KINDS.get(meta.get("mimeType", ""), "file")
        if fmt not in EXPORT_BY_KIND.get(kind, ()):
            raise MailError("That file can't be exported as " + str(fmt)[:10])
        title = clean_name(meta.get("name", ""))
        if fmt == "csv" and tab:
            rows = self.sheets.read(fid, check_range(tab))
            return self._save(title + ".csv", csv_text(rows).encode())
        mime, ext = EXPORTS[fmt]
        data = self._fetch(f"{GDRIVE}/{fid}/export?" + urlencode({"mimeType": mime}), {"Authorization": f"Bearer {self._m.token('google')}"})
        return self._save(title + ext, data)

    @staticmethod
    def _check_downloadable(kind: str, size) -> None:
        if kind == "folder":
            raise MailError("That's a folder. Open it instead.")
        if str(size or "").isdigit() and int(size) > MAX_DOWNLOAD:
            raise MailError("That file is too large to download here")

    # ---- Google Docs
    def doc_read(self, doc_id: str) -> dict:
        doc = self._call("google", "GET", f"{GDOCS}/{check_id(doc_id)}")

        def text(content) -> str:
            out = []
            for el in content or []:
                for run in (el.get("paragraph") or {}).get("elements", []):
                    out.append((run.get("textRun") or {}).get("content", ""))
                for row in (el.get("table") or {}).get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        out.append(text(cell.get("content")))
            return "".join(out)

        return {"title": doc.get("title", ""), "text": text((doc.get("body") or {}).get("content")).strip()[:MAX_DOC_TEXT]}

    def doc_append(self, doc_id: str, text: str) -> None:
        text = str(text or "")
        if not text.strip() or len(text) > MAX_DOC_TEXT:
            raise MailError("Write some text to add (not too long)")
        self._call("google", "POST", f"{GDOCS}/{check_id(doc_id)}:batchUpdate", {"requests": [{"insertText": {"endOfSegmentLocation": {}, "text": "\n" + text}}]})

    # ---- Google Sheets
    def sheet_read(self, sheet_id: str, rng: str, formulas: bool = False) -> list:
        return self.sheets.read(sheet_id, rng, formulas)

    def sheet_write(self, sheet_id: str, rng: str, values) -> None:
        self.sheets.write(sheet_id, rng, values)
