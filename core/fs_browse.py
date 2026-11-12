"""Read-only folder browsing for the in-app "Browse…" dialog, so nobody has to type or paste paths.
Only names are listed (never file contents), and only inside the user's home and mounted drives."""
import os
import time
from pathlib import Path

from core.bridge import ApiError

MAX_ENTRIES = 1500
MAX_RESULTS = 60
SKIP = {"node_modules", ".git", ".cache", ".venv", "venv", "__pycache__", ".npm", ".cargo", ".rustup", "site-packages"}
PLACES = ("Documents", "Desktop", "Downloads", "Projects", "Pictures", "Videos", "Music")


def _roots(home: Path) -> list:
    out = [home]
    for base in ("/media", "/mnt", f"/run/media/{os.environ.get('USER', '')}"):
        if os.path.isdir(base):
            out.append(Path(base))
    return [Path(os.path.realpath(r)) for r in out]


class FolderBrowser:
    def __init__(self, home=None):
        self.home = Path(home) if home else Path.home()

    def _inside(self, real: Path) -> bool:
        return any(real == r or r in real.parents for r in _roots(self.home))

    def _resolve(self, path: str) -> Path:
        if not path:
            return Path(os.path.realpath(self.home))
        if "\0" in path or len(path) > 4096:
            raise ApiError("That folder path isn't valid.")
        p = Path(os.path.realpath(os.path.expanduser(path)))
        if not self._inside(p):
            raise ApiError("NOVA can only browse your home folder and connected drives.")
        return p

    def places(self) -> list:
        out = [{"name": "Home", "path": str(self.home)}]
        out += [{"name": n, "path": str(self.home / n)} for n in PLACES if (self.home / n).is_dir()]
        out += [{"name": r.name or str(r), "path": str(r)} for r in _roots(self.home)[1:]]
        return out

    def list(self, path: str = "", hidden: bool = False, files: bool = False) -> dict:
        p = self._resolve(path)
        if not p.is_dir():
            raise ApiError("That isn't a folder (or it no longer exists).")
        try:
            names = sorted(os.scandir(p), key=lambda e: e.name.lower())
        except PermissionError:
            raise ApiError("You don't have permission to open that folder.")
        except OSError:
            raise ApiError("Couldn't open that folder.")
        dirs, count, found = [], 0, []
        for e in names:
            if not hidden and e.name.startswith("."):
                continue
            try:
                is_dir = e.is_dir()
            except OSError:
                continue
            if is_dir and len(dirs) < MAX_ENTRIES:
                dirs.append({"name": e.name, "path": str(p / e.name)})
            elif not is_dir:
                count += 1
                if files and len(found) < MAX_ENTRIES:
                    try:
                        found.append({"name": e.name, "path": str(p / e.name), "size": e.stat().st_size})
                    except OSError:
                        pass
        parent = p.parent if p.parent != p and self._inside(p.parent) else None
        return {"path": str(p), "parent": str(parent) if parent else None, "folders": dirs, "fileCount": count, "places": self.places(),
                **({"files": found} if files else {})}

    def search(self, query: str, path: str = "", hidden: bool = False, budget: float = 3.0) -> dict:
        q = query.strip().lower()
        if not q:
            return {"results": [], "truncated": False}
        root = self._resolve(path)
        start, results, truncated = time.monotonic(), [], False
        for cur, dirs, _ in os.walk(root, followlinks=False):
            depth = len(Path(cur).relative_to(root).parts)
            dirs[:] = sorted(d for d in dirs if d not in SKIP and (hidden or not d.startswith(".")))
            if depth >= 6:
                dirs[:] = []
            for d in dirs:
                if q in d.lower():
                    full = Path(cur) / d
                    results.append({"name": d, "path": str(full), "where": str(Path(cur))})
            if len(results) >= MAX_RESULTS or time.monotonic() - start > budget:
                truncated = True
                break
        return {"results": results[:MAX_RESULTS], "truncated": truncated}
