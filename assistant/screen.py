"""Screen guide: "where is the Save button?", "what's on my screen?", "click Save". Takes a screenshot (Spectacle), reads the words on it with Tesseract OCR, and says
where the thing is ("at the top left of the screen"), circles it (assistant.lasso) or, for a click, hands its position to assistant.tools. Everything stays on this
computer: the screenshot lives in a private temporary file that is deleted straight after it has been read."""
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

MIN_CONF, MATCH_RATIO, MAX_READ_CHARS, RUN_TIMEOUT_S = 40, 0.8, 400, 25
CLICK_MATCH_RATIO = 0.9              # a click needs a near-exact match: "end" must never find "Send", "remote" must never find "Remove"


@dataclass(frozen=True)
class Word:
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float


@dataclass(frozen=True)
class Mark:
    """The box round something on the screen, as fractions (0..1) of the screen, so it does not depend on scaling or resolution."""
    fx: float
    fy: float
    fw: float
    fh: float


@dataclass(frozen=True)
class Hit:
    label: str
    cx: float                      # centre, in screenshot pixels
    cy: float
    width: int                     # screenshot size in pixels
    height: int
    box: tuple = (0, 0, 0, 0)      # left, top, width, height in screenshot pixels

    def mark(self) -> Mark:
        w, h = self.width or 1, self.height or 1
        return Mark(self.box[0] / w, self.box[1] / h, self.box[2] / w, self.box[3] / h)


def _fail(say: str):
    from assistant.actions import Result
    return Result(False, say)


def parse_tsv(tsv: str):
    """([Word, ...] with real confidence, (page width, page height)) from `tesseract ... tsv` output."""
    words, size = [], (0, 0)
    for line in str(tsv or "").splitlines()[1:]:
        c = line.split("\t")
        if len(c) < 12:
            continue
        try:
            level, left, top, w, h, conf = int(c[0]), int(c[6]), int(c[7]), int(c[8]), int(c[9]), float(c[10])
        except ValueError:
            continue
        if level == 1:
            size = (w, h)
        elif level == 5 and conf >= MIN_CONF and c[11].strip():
            words.append(Word(c[11].strip(), left, top, w, h, conf))
    return words, size


def screen_info(default=(1920, 1080)):
    """(width, height, how many screens) in the desktop's own (scaled) pixels, which is what the pointer moves in. The screenshot can be bigger on a scaled
    display. Call it on the GUI thread (AssistantService keeps a cached copy for the voice thread)."""
    try:
        from PySide6.QtGui import QGuiApplication
        screens = QGuiApplication.screens() if QGuiApplication.instance() else []
        if screens:
            g = QGuiApplication.primaryScreen().geometry()
            return g.width(), g.height(), len(screens)
    except Exception:                                    # noqa: BLE001 — no Qt / no display: fall back to the screenshot size
        pass
    return default[0], default[1], 1


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def find_target(words: list, target: str, ratio: float = MATCH_RATIO):
    """The words on screen that spell `target` (best by OCR confidence), or None. A letter misread is tolerated, a different word is not."""
    want = [_norm(t) for t in str(target or "").split() if _norm(t)]
    if not want:
        return None
    best, best_conf = None, -1.0
    for i in range(len(words) - len(want) + 1):
        run = words[i:i + len(want)]
        if all(a and SequenceMatcher(None, _norm(w.text), a).ratio() >= ratio for w, a in zip(run, want)):
            conf = sum(w.conf for w in run) / len(run)
            if conf > best_conf:
                best, best_conf = run, conf
    return best


def clean_target(target: str) -> str:
    """Drops the filler around a spoken target: "the save button" becomes "save"."""
    t = re.sub(r"^(?:the|my|a)\s+", "", " ".join(str(target or "").split()), flags=re.I)
    return re.sub(r"\s+(?:button|menu|icon|option|tab|link|field|setting|settings option)$", "", t, flags=re.I).strip()


def describe_position(cx: float, cy: float, width: int, height: int) -> str:
    col = 0 if cx < width / 3 else 2 if cx > 2 * width / 3 else 1
    row = 0 if cy < height / 3 else 2 if cy > 2 * height / 3 else 1
    return {(0, 0): "at the top left", (0, 1): "at the top", (0, 2): "at the top right", (1, 0): "on the left", (1, 1): "in the middle", (1, 2): "on the right",
            (2, 0): "at the bottom left", (2, 1): "at the bottom", (2, 2): "at the bottom right"}[(row, col)]


class ScreenGuide:
    def __init__(self, run=subprocess.run, which=shutil.which, tmp=None, mark=None):
        """mark: called with a Mark when something has been found, so it can be circled on the screen (the lasso)."""
        self._run, self._which, self._tmp, self._mark = run, which, tmp, mark

    def _read(self):
        """((words, (w, h)), error text or ""). The screenshot is deleted before returning."""
        if not self._which("tesseract"):
            return None, "I need Tesseract installed to read the screen: sudo zypper install tesseract-ocr tesseract-ocr-traineddata-english"
        if not self._which("spectacle"):
            return None, "I couldn't take a screenshot: Spectacle isn't installed"
        fd, path = tempfile.mkstemp(suffix=".png", prefix="nova-screen-", dir=self._tmp)
        os.close(fd)
        os.chmod(path, 0o600)
        try:
            shot = self._run([self._which("spectacle"), "-b", "-n", "-f", "-o", path], capture_output=True, text=True, timeout=RUN_TIMEOUT_S)
            if shot.returncode != 0 or not Path(path).stat().st_size:
                return None, "I couldn't take a screenshot"
            ocr = self._run([self._which("tesseract"), path, "stdout", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=RUN_TIMEOUT_S)
            if ocr.returncode != 0:
                return None, "I couldn't read the screen"
            return parse_tsv(ocr.stdout), ""
        except (OSError, subprocess.TimeoutExpired):
            return None, "I couldn't read the screen"
        finally:
            Path(path).unlink(missing_ok=True)

    def locate(self, target: str, strict: bool = False):
        """(Hit, "") for the best match of `target` on the screen, or (None, a sentence that is safe to say aloud). strict: near-exact matches only (for clicks)."""
        read, err = self._read()
        if read is None:
            return None, err
        words, (w, h) = read
        target = clean_target(target)
        found = find_target(words, target, CLICK_MATCH_RATIO if strict else MATCH_RATIO)
        if not found:
            return None, f"I couldn't see {target or 'that'} on the screen"
        left, top = min(x.left for x in found), min(x.top for x in found)
        right, bottom = max(x.left + x.width for x in found), max(x.top + x.height for x in found)
        return Hit(" ".join(x.text for x in found), (left + right) / 2, (top + bottom) / 2, w or 1, h or 1, (left, top, right - left, bottom - top)), ""

    def show_mark(self, hit: Hit) -> None:
        if self._mark is None:
            return
        try:
            self._mark(hit.mark())
        except Exception:                                 # noqa: BLE001 — the ring is a nicety: it must never stop the answer
            pass

    def where_is(self, target: str):
        from assistant.actions import Result
        hit, err = self.locate(target)
        if hit is None:
            return _fail(err)
        self.show_mark(hit)
        return Result(True, f"I can see {hit.label} {describe_position(hit.cx, hit.cy, hit.width, hit.height)} of the screen")

    def read_screen(self):
        from assistant.actions import Result
        read, err = self._read()
        if read is None:
            return _fail(err)
        words, _ = read
        if not words:
            return Result(True, "I can't see any text on the screen")
        lines, band = [], None
        for x in sorted(words, key=lambda x: (x.top // 20, x.left)):
            if band is None or abs(x.top - band) > 20:
                lines.append([])
                band = x.top
            lines[-1].append(x.text)
        text = ". ".join(" ".join(l) for l in lines)
        return Result(True, "On your screen: " + (text[:MAX_READ_CHARS].rsplit(" ", 1)[0] if len(text) > MAX_READ_CHARS else text))
