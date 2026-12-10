"""Google Sheets: tabs, ranges, append, add rows/columns, and CSV text for export."""
import csv
import io
import re
from urllib.parse import quote, urlencode

from core.mail_oauth import MailError
from core.workspace import check_id

GSHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
MAX_ROWS, MAX_COLS, MAX_CELL = 200, 50, 5000
MAX_ADD = 1000
_RANGE = re.compile(r"[A-Za-z0-9_ !:$'.\-]{1,100}\Z")
_TITLE = re.compile(r"[^\[\]*?:/\\]{1,100}\Z")


def check_range(value) -> str:
    if not isinstance(value, str) or not _RANGE.match(value) or ".." in value:
        raise MailError("That range isn't valid (for example Sheet1!A1:C10)")
    return value


def check_grid(values) -> list:
    if (not isinstance(values, list) or not values or len(values) > MAX_ROWS
            or not all(isinstance(r, list) and 0 < len(r) <= MAX_COLS for r in values)):
        raise MailError("Send a grid of values (up to 200 rows and 50 columns)")
    grid = [[str(c) for c in r] for r in values]
    if any(len(c) > MAX_CELL for r in grid for c in r):
        raise MailError("A cell is too long")
    return grid


def check_tab_title(value) -> str:
    title = " ".join(str(value or "").split())
    if not _TITLE.match(title):
        raise MailError("A tab name can't be empty or contain [ ] * ? : / \\")
    return title


def csv_text(rows: list) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\r\n").writerows(rows)
    return out.getvalue()


class SheetsOps:
    def __init__(self, call):
        self._call = call

    def _url(self, sheet_id: str, tail: str = "") -> str:
        return f"{GSHEETS}/{check_id(sheet_id)}{tail}"

    def create(self, title: str) -> dict:
        title = " ".join(str(title or "").split())[:200]
        if not title:
            raise MailError("Give the spreadsheet a title")
        s = self._call("POST", GSHEETS, {"properties": {"title": title}})
        return {"id": s.get("spreadsheetId", ""), "name": (s.get("properties") or {}).get("title", title)}

    def meta(self, sheet_id: str) -> dict:
        s = self._call("GET", self._url(sheet_id, "?" + urlencode({"fields": "properties.title,sheets.properties(sheetId,title,index,gridProperties)"})))
        tabs = [{"id": (t.get("properties") or {}).get("sheetId", 0), "title": (t.get("properties") or {}).get("title", ""),
                 "rows": ((t.get("properties") or {}).get("gridProperties") or {}).get("rowCount", 0),
                 "cols": ((t.get("properties") or {}).get("gridProperties") or {}).get("columnCount", 0)} for t in s.get("sheets", [])]
        return {"title": (s.get("properties") or {}).get("title", ""), "tabs": tabs}

    def read(self, sheet_id: str, rng: str, formulas: bool = False) -> list:
        tail = f"/values/{quote(check_range(rng), safe='')}" + ("?valueRenderOption=FORMULA" if formulas else "")
        rows = [[str(c) for c in r] for r in self._call("GET", self._url(sheet_id, tail)).get("values", [])]
        width = max((len(r) for r in rows), default=0)
        return [r + [""] * (width - len(r)) for r in rows]

    def write(self, sheet_id: str, rng: str, values, raw: bool = False) -> None:
        rng, grid = check_range(rng), check_grid(values)
        mode = "RAW" if raw else "USER_ENTERED"                        # USER_ENTERED lets =SUM(A1:A3) and numbers behave as in the Sheets app
        self._call("PUT", self._url(sheet_id, f"/values/{quote(rng, safe='')}?valueInputOption={mode}"), {"range": rng, "majorDimension": "ROWS", "values": grid})

    def append(self, sheet_id: str, rng: str, values) -> None:
        rng, grid = check_range(rng), check_grid(values)
        self._call("POST", self._url(sheet_id, f"/values/{quote(rng, safe='')}:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS"),
                   {"majorDimension": "ROWS", "values": grid})

    def _batch(self, sheet_id: str, requests: list) -> dict:
        return self._call("POST", self._url(sheet_id, ":batchUpdate"), {"requests": requests})

    @staticmethod
    def _tab_id(value) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise MailError("That tab isn't valid")
        return value

    def add_tab(self, sheet_id: str, title: str) -> dict:
        res = self._batch(sheet_id, [{"addSheet": {"properties": {"title": check_tab_title(title)}}}])
        p = ((res.get("replies") or [{}])[0].get("addSheet") or {}).get("properties") or {}
        return {"id": p.get("sheetId", 0), "title": p.get("title", title)}

    def delete_tab(self, sheet_id: str, tab_id) -> None:
        self._batch(sheet_id, [{"deleteSheet": {"sheetId": self._tab_id(tab_id)}}])

    def rename_tab(self, sheet_id: str, tab_id, title: str) -> None:
        self._batch(sheet_id, [{"updateSheetProperties": {"properties": {"sheetId": self._tab_id(tab_id), "title": check_tab_title(title)}, "fields": "title"}}])

    def add_dimension(self, sheet_id: str, tab_id, dimension: str, count: int = 1) -> None:
        if dimension not in ("ROWS", "COLUMNS") or not isinstance(count, int) or not 0 < count <= MAX_ADD:
            raise MailError("Choose rows or columns (1 to 1000)")
        self._batch(sheet_id, [{"appendDimension": {"sheetId": self._tab_id(tab_id), "dimension": dimension, "length": count}}])
