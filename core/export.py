"""Markdown export into ~/Documents/NOVA Exports. Only ever creates new files."""
import os
from datetime import datetime
from pathlib import Path

from core.recording import slug


def export_dir() -> Path:
    d = Path(os.environ.get("NOVA_EXPORT_DIR") or Path.home() / "Documents" / "NOVA Exports")
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _write_new(name: str, text: str) -> str:
    base, n = export_dir(), 0
    while True:
        p = base / (name if n == 0 else name.replace(".md", f"-{n}.md"))
        try:
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never overwrites
            break
        except FileExistsError:
            n += 1
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return str(p)


def _ts(s) -> str:
    s = int(s)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def meeting_markdown(session: dict, recordings: list) -> str:
    lines = [f"# {session['title']}", "", f"- Started: {session['startedAt']}",
             f"- Duration: {_ts(session['duration'])}"]
    for r in recordings:
        if r["path"]:
            lines.append(f"- Recording: {r['path']}")
    lines += ["", "## Notes", ""]
    ready = [r for r in recordings if r["status"] == "ready" and r["startedWall"]]
    for n in session["notes"]:
        pos = ""
        if ready and n.get("wall"):
            v = n["wall"] - ready[0]["startedWall"]
            pos = f" _(video {_ts(max(v, 0))})_"
        lines.append(f"- **{_ts(n['offset'])}**{pos} {n['text']}")
    if not session["notes"]:
        lines.append("_No notes were taken._")
    return "\n".join(lines) + "\n"


def export_meeting(session: dict, recordings: list) -> str:
    return _write_new(f"meeting-{slug(session['title'])}-{session['id']}.md", meeting_markdown(session, recordings))


def export_notes(notes: list) -> str:
    out = [f"# NOVA notes — exported {datetime.now():%Y-%m-%d %H:%M}", ""]
    for n in notes:
        out += [f"## {n['title'] or 'Untitled'}" + (" 📌" if n["pinned"] else ""), "", n["body"].rstrip(), ""]
    return _write_new(f"notes-{datetime.now():%Y%m%d-%H%M%S}.md", "\n".join(out))
