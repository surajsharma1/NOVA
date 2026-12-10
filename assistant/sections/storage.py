"""Storage: what NOVA's Storage page could clean. (How full the drives are and the biggest files are the existing disk_usage and biggest_files tools; deleting anything is trash_files, which always asks.)"""
from assistant.sections.base import SectionBase
from assistant.sections.match import count, join_names
from assistant.toolkit import ToolResult, _t

SAY_COUNT = 4


class Storage(SectionBase):
    TOOLS = (
        _t("storage_cleanups", "the cleanups NOVA's Storage page offers on this computer (trash, caches, old logs…). Lists them only; it deletes nothing", "read"),
    )

    def storage_cleanups(self) -> ToolResult:
        rows = self.api("storage.catalog")
        if not rows:
            return ToolResult(True, "There are no cleanups available on this computer.")
        labels = [r["label"] for r in rows]
        shown = join_names(labels[:SAY_COUNT]) + (f" and {len(labels) - SAY_COUNT} more" if len(labels) > SAY_COUNT else "")
        full = "; ".join(f"{r['label']}: {r['hint']}" + (" (needs administrator rights)" if r.get("root") else "") for r in rows)
        return ToolResult(True, f"{count(len(labels), 'cleanup')} available: {full}", f"I can offer {count(len(labels), 'cleanup')}: {shown}. Open Storage to run them.")
