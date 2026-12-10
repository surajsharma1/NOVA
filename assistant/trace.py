"""What the assistant did while answering, step by step: the tool it ran, with which arguments, what came back and how long it took (the collapsible trace
under each answer in the Assistant page). One Trace belongs to one Assistant; it is cleared at the start of every request and may be read from another thread
while the request is still running."""
import itertools
import threading
import time

MAX_VALUE_CHARS = 400
MAX_RESULT_CHARS = 1500


def _short(value, limit):
    text = value if isinstance(value, str) else str(value)
    return text if len(text) <= limit else text[:limit] + "…"


def label_of(name: str) -> str:
    return name.replace("_", " ").capitalize()


class Trace:
    def __init__(self, clock=time.monotonic):
        self._clock, self._lock, self._ids = clock, threading.Lock(), itertools.count(1)
        self._steps: list = []

    def reset(self) -> None:
        with self._lock:
            self._steps = []

    def begin(self, name: str, args=None, kind: str = "tool") -> int:
        """A step that is running now. Returns its id for finish()."""
        step = {"id": next(self._ids), "kind": kind, "name": name, "label": label_of(name), "args": {k: _short(v, MAX_VALUE_CHARS) for k, v in dict(args or {}).items()},
                "status": "running", "text": "", "ms": 0, "_t0": self._clock()}
        with self._lock:
            self._steps.append(step)
        return step["id"]

    def finish(self, step_id: int, ok: bool, text: str = "") -> None:
        with self._lock:
            for step in self._steps:
                if step["id"] == step_id:
                    step.update(status="ok" if ok else "failed", text=_short(text or "", MAX_RESULT_CHARS), ms=int((self._clock() - step["_t0"]) * 1000))
                    return

    def note(self, kind: str, label: str, text: str = "", status: str = "ok", name: str = "") -> int:
        """A step with nothing to wait for: which brain answered, or an action that waits for the user's yes (status "waiting")."""
        step_id = self.begin(name or kind, kind=kind)
        with self._lock:
            for step in self._steps:
                if step["id"] == step_id:
                    step.update(label=label, status=status, text=_short(text, MAX_RESULT_CHARS), ms=0)
        return step_id

    def snapshot(self) -> list:
        with self._lock:
            return [{k: v for k, v in s.items() if not k.startswith("_")} for s in self._steps]
