"""Google Docs: structured reading (headings, bold/italic, lists, tables) and editing through documents.batchUpdate."""
import re

from core.mail_oauth import MailError
from core.workspace import check_id

GDOCS = "https://docs.googleapis.com/v1/documents"
MAX_DOC_TEXT, MAX_BLOCKS, MAX_FIND = 50_000, 3000, 500
HEADINGS = {"TITLE": "title", "SUBTITLE": "subtitle", **{f"HEADING_{n}": f"h{n}" for n in range(1, 7)}}
ORDERED = ("DECIMAL", "ZERO_DECIMAL", "ALPHA", "UPPER_ALPHA", "ROMAN", "UPPER_ROMAN")


def _runs(elements) -> list:
    out = []
    for el in elements or []:
        run = el.get("textRun")
        if not run or not run.get("content", "").replace("\n", ""):
            continue
        st = run.get("textStyle") or {}
        out.append({"t": run["content"].replace("\n", ""), "b": bool(st.get("bold")), "i": bool(st.get("italic")), "u": bool(st.get("underline")),
                    "link": ((st.get("link") or {}).get("url", ""))})
    return out


def _plain(runs: list) -> str:
    return "".join(r["t"] for r in runs)


def parse_blocks(doc: dict) -> list:
    lists = doc.get("lists") or {}
    blocks = []

    def walk(content):
        for el in content or []:
            para = el.get("paragraph")
            if para:
                runs = _runs(para.get("elements"))
                style = (para.get("paragraphStyle") or {}).get("namedStyleType", "NORMAL_TEXT")
                bullet = para.get("bullet")
                if bullet:
                    lvl = (bullet.get("nestingLevel") or 0)
                    props = (((lists.get(bullet.get("listId", ""), {}).get("listProperties") or {}).get("nestingLevels")) or [{}] * (lvl + 1))
                    glyph = (props[lvl] if lvl < len(props) else {}).get("glyphType", "")
                    blocks.append({"type": "ol" if glyph in ORDERED else "ul", "level": lvl, "runs": runs})
                elif runs or style in HEADINGS:
                    blocks.append({"type": HEADINGS.get(style, "p"), "runs": runs})
                else:
                    blocks.append({"type": "p", "runs": []})
            table = el.get("table")
            if table:
                rows = [[_plain([r for p in (c.get("content") or []) for r in _runs((p.get("paragraph") or {}).get("elements"))]) for c in row.get("tableCells", [])]
                        for row in table.get("tableRows", [])]
                blocks.append({"type": "table", "rows": rows, "runs": []})

    walk((doc.get("body") or {}).get("content"))
    while blocks and blocks[-1]["type"] == "p" and not blocks[-1]["runs"]:
        blocks.pop()
    return blocks[:MAX_BLOCKS]


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


class DocsOps:
    def __init__(self, call):
        self._call = call

    def create(self, title: str) -> dict:
        title = " ".join(str(title or "").split())[:200]
        if not title:
            raise MailError("Give the document a title")
        doc = self._call("POST", GDOCS, {"title": title})
        return {"id": doc.get("documentId", ""), "name": doc.get("title", title)}

    def read(self, doc_id: str) -> dict:
        doc = self._call("GET", f"{GDOCS}/{check_id(doc_id)}")
        blocks = parse_blocks(doc)
        lines = [(" | ".join(" ".join(r) for r in b["rows"]) if b["type"] == "table" else _plain(b["runs"])) for b in blocks]
        text = "\n".join(lines)[:MAX_DOC_TEXT]
        end = max((e.get("endIndex", 1) for e in (doc.get("body") or {}).get("content", [])), default=1)
        return {"title": doc.get("title", ""), "text": text, "blocks": blocks, "words": word_count(text), "end": end}

    def _end_index(self, doc_id: str) -> int:
        content = (self._call("GET", f"{GDOCS}/{check_id(doc_id)}?fields=body.content.endIndex").get("body") or {}).get("content", [])
        return max(1, max((e.get("endIndex", 1) for e in content), default=1) - 1)

    def _batch(self, doc_id: str, requests: list) -> dict:
        return self._call("POST", f"{GDOCS}/{check_id(doc_id)}:batchUpdate", {"requests": requests})

    @staticmethod
    def _text(value, what: str = "text") -> str:
        text = str(value or "")
        if not text.strip() or len(text) > MAX_DOC_TEXT:
            raise MailError(f"Write some {what} (not too long)")
        return text

    def edit(self, doc_id: str, action: str, p: dict) -> dict:
        """action: append | paragraph | heading | replace."""
        if action in ("append", "paragraph"):
            self._batch(doc_id, [{"insertText": {"endOfSegmentLocation": {}, "text": "\n" + self._text(p.get("text"))}}])
            return {}
        if action == "heading":
            text, level = self._text(p.get("text"), "heading text"), p.get("level", 1)
            if not isinstance(level, int) or not 1 <= level <= 6:
                raise MailError("Heading level must be 1 to 6")
            at = self._end_index(doc_id)
            start, stop = at + 1, at + 1 + len(text) + 1
            self._batch(doc_id, [
                {"insertText": {"location": {"index": at}, "text": "\n" + text + "\n"}},
                {"updateParagraphStyle": {"range": {"startIndex": start, "endIndex": stop}, "paragraphStyle": {"namedStyleType": f"HEADING_{level}"}, "fields": "namedStyleType"}},
                {"updateParagraphStyle": {"range": {"startIndex": stop, "endIndex": stop + 1}, "paragraphStyle": {"namedStyleType": "NORMAL_TEXT"}, "fields": "namedStyleType"}}])
            return {}
        if action == "replace":
            find, new = str(p.get("find") or ""), str(p.get("replace") or "")
            if not find or len(find) > MAX_FIND or len(new) > MAX_DOC_TEXT:
                raise MailError("Enter the text to find")
            res = self._batch(doc_id, [{"replaceAllText": {"containsText": {"text": find, "matchCase": bool(p.get("matchCase", False))}, "replaceText": new}}])
            changed = ((res.get("replies") or [{}])[0].get("replaceAllText") or {}).get("occurrencesChanged", 0)
            return {"changed": int(changed or 0)}
        raise MailError("That edit isn't supported")
