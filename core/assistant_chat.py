"""The Assistant page's chat. It is a typed way into the very same brain the voice assistant uses (rules, tools, the AI agent), so what you can say you can also type.

A request runs on a worker thread (tools such as searching, docker or a workflow can take seconds) and the page polls for the answer. Only the last MAX_HISTORY
messages are kept, in memory: nothing about the conversation is written to disk by this module."""
import itertools
import threading
import time
from collections import deque

from core.bridge import ApiError

MAX_TEXT = 2000
MAX_HISTORY = 40
UNAVAILABLE = "The assistant isn't available right now. Restart NOVA, or turn the assistant on in Settings."
FAILED = "Sorry, something went wrong on my side."


class AssistantChat:
    def __init__(self, brain, clock=time.time):
        self._brain, self._clock = brain, clock
        self._history, self._jobs, self._ids = deque(maxlen=MAX_HISTORY), {}, itertools.count(1)
        self._lock, self._running = threading.Lock(), None

    def _record(self, role: str, text: str, ok: bool = True, steps=None, draft=None) -> None:
        message = {"role": role, "text": text, "ok": ok, "at": self._clock()}
        if steps:
            message["steps"] = steps
        if draft:
            message["draft"] = draft
        self._history.append(message)

    def _steps(self) -> list:
        trace = getattr(self._brain, "trace", None)
        return trace.snapshot() if trace is not None else []

    def _draft(self):
        """The e-mail waiting for a yes, as fields the page can edit (None when nothing like that is waiting)."""
        pending = getattr(self._brain, "pending_draft", None)
        return pending() if pending else None

    def _confirming(self) -> bool:
        asking = getattr(self._brain, "expecting", None)
        return bool(asking and asking())

    def send(self, text) -> int:
        text = str(text or "").strip()
        if not text:
            raise ApiError("Type something first.")
        if len(text) > MAX_TEXT:
            raise ApiError(f"That is too long (the limit is {MAX_TEXT} characters).")
        with self._lock:
            if self._running is not None:
                raise ApiError("I'm still working on your last request.")
            job = next(self._ids)
            self._running = job
            self._jobs = {job: {"status": "running"}}
            self._record("user", text)
        threading.Thread(target=self._work, args=(job, text), daemon=True, name="nova-chat").start()
        return job

    def _work(self, job: int, text: str) -> None:
        try:
            if self._brain is None:
                ok, say = False, UNAVAILABLE
            else:
                result = self._brain.handle(text)
                ok, say = bool(result.ok), str(result.say or "")
        except Exception:                                                  # noqa: BLE001 — a tool failing must never take the page down; details are in the log
            from core.bridge import log
            log.exception("assistant chat request failed")
            ok, say = False, FAILED
        steps, draft = self._steps(), self._draft() if ok else None
        answer = {"status": "done", "ok": ok, "say": say, "confirm": ok and self._confirming(), "steps": steps, "draft": draft}
        with self._lock:
            self._record("assistant", say, ok, steps, draft)
            self._jobs[job] = answer
            self._running = None

    def poll(self, job) -> dict:
        with self._lock:
            found = dict(self._jobs.get(job) or {"status": "unknown"})
        if found.get("status") == "running":
            found["steps"] = self._steps()                              # the page shows each step as it happens
        return found

    def _idle(self) -> None:
        with self._lock:
            if self._running is not None:
                raise ApiError("I'm still working on your last request.")

    def edit_draft(self, fields) -> dict:
        """The user changed the To / Subject / Body on screen: the next yes sends exactly that."""
        edit = getattr(self._brain, "edit_pending", None)
        if edit is None:
            raise ApiError(UNAVAILABLE)
        self._idle()
        result = edit(fields if isinstance(fields, dict) else {})            # (may wait on the mail server: not under the chat lock)
        return {"ok": bool(result.ok), "say": str(result.say or ""), "draft": self._draft()}

    def save_draft(self, fields) -> dict:
        """Keep the waiting e-mail as a Gmail draft instead of sending it."""
        save = getattr(self._brain, "save_pending_draft", None)
        if save is None:
            raise ApiError(UNAVAILABLE)
        self._idle()
        result = save(fields if isinstance(fields, dict) else {})
        with self._lock:
            self._record("assistant", str(result.say or ""), bool(result.ok), self._steps())
        return {"ok": bool(result.ok), "say": str(result.say or ""), "draft": self._draft()}

    def cancel(self) -> dict:
        """Discard whatever is waiting for a yes (a draft, a delete…), even after it has expired. Never reaches the AI."""
        cancel = getattr(self._brain, "cancel_pending", None)
        if cancel is None:
            raise ApiError(UNAVAILABLE)
        self._idle()
        cancel()
        with self._lock:
            self._record("assistant", "Okay, cancelled")
        return {"ok": True, "say": "Okay, cancelled"}

    def history(self) -> list:
        with self._lock:
            return [dict(m) for m in self._history]

    def state(self) -> dict:
        with self._lock:
            busy = self._running is not None
        return {"confirm": (not busy) and self._confirming(), "busy": busy}

    def clear(self) -> None:
        with self._lock:
            self._history.clear()


def register(dispatcher, chat: AssistantChat) -> None:
    """Make the chat reachable from the Assistant page. (The lock screen blocks these like every other page call: only the engine's OPEN list is usable while locked.)"""
    dispatcher.register("assistant.send", lambda p: {"jobId": chat.send(p.get("text"))})
    dispatcher.register("assistant.poll", lambda p: chat.poll(p.get("jobId")))
    dispatcher.register("assistant.history", lambda p: chat.history())
    dispatcher.register("assistant.editDraft", lambda p: chat.edit_draft(p.get("fields")))
    dispatcher.register("assistant.saveDraft", lambda p: chat.save_draft(p.get("fields")))
    dispatcher.register("assistant.cancel", lambda p: chat.cancel())
    dispatcher.register("assistant.state", lambda p: chat.state())
    dispatcher.register("assistant.clear", lambda p: (chat.clear(), {})[1])
