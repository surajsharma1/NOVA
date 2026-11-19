"""How NOVA answers during a call: the answer settings, and answering the other side's questions by itself.

A question from "Them" is answered as soon as it has been transcribed (or after the short pause chosen in the settings; more
speech during the pause restarts it, and the recent transcript is always part of what the assistant sees, so a question that
arrives in two pieces is answered once with both). Only questions heard while listening are answered; nothing from before
listening started is ever replayed."""
import json
import logging
import threading
import time

from core.ai import ANSWER_STYLES, BUSY, AiError

log = logging.getLogger("nova.answers")

DELAYS = {"instant": 0.0, "fast": 0.6, "normal": 1.5}   # seconds to wait after the other side's last words
DEFAULT_PREFS = {"auto": True, "speed": "instant", "length": "brief", "fontSize": 16}
FONT_RANGE = (12, 32)
MIN_WORDS = 3          # one- and two-word fragments ("Why Python?") are too often speech-to-text noise
STALE_S = 20           # a question that could not be answered within this long is dropped
RETRY_S = 0.3          # while the previous answer is still being written


def validate_prefs(raw) -> dict:
    """Settings merged over the defaults with types and ranges enforced; unknown keys are dropped."""
    if not isinstance(raw, dict):
        raise AiError("bad", "Answer settings must be an object")
    out = dict(DEFAULT_PREFS)
    for key, value in raw.items():
        if key == "auto" and isinstance(value, bool):
            out[key] = value
        elif key == "speed" and value in DELAYS:
            out[key] = value
        elif key == "length" and value in ANSWER_STYLES:
            out[key] = value
        elif key == "fontSize" and isinstance(value, int) and not isinstance(value, bool) and FONT_RANGE[0] <= value <= FONT_RANGE[1]:
            out[key] = value
        elif key in DEFAULT_PREFS:
            raise AiError("bad", f"Invalid value for “{key}”")
    return out


class AnswerPrefs:
    def __init__(self, settings):
        self._settings = settings

    def get(self) -> dict:
        try:
            return validate_prefs(json.loads(self._settings.get("answer_prefs") or "{}"))
        except (ValueError, AiError):
            return dict(DEFAULT_PREFS)

    def set(self, raw) -> dict:
        prefs = validate_prefs({**self.get(), **raw} if isinstance(raw, dict) else raw)
        self._settings.set("answer_prefs", json.dumps(prefs))
        return prefs


class AutoAnswer:
    def __init__(self, prefs: AnswerPrefs, buffer, ai, listening, timer=threading.Timer, clock=time.monotonic):
        self._prefs, self._ai, self._listening, self._timer_cls, self._clock = prefs, ai, listening, timer, clock
        self._lock, self._timer, self._pending = threading.Lock(), None, None    # _pending: (what they said, when)
        self._generation = 0       # a timer that was replaced while it was already firing must not answer early
        buffer.subscribe(self._on_line)

    def _on_line(self, line: dict) -> None:
        if line["speaker"] != "Them":
            return
        with self._lock:
            if line["question"] and len(line["text"].split()) >= MIN_WORDS:
                self._pending = (line["text"], self._clock())
            if self._pending:
                self._schedule(DELAYS[self._prefs.get()["speed"]])    # more speech restarts the wait

    def _schedule(self, wait: float) -> None:
        if self._timer:
            self._timer.cancel()
        self._generation += 1
        self._timer = self._timer_cls(wait, self._fire, args=(self._generation,))
        self._timer.daemon = True
        self._timer.start()

    def _fire(self, generation: int) -> None:
        with self._lock:
            pending = self._pending
            if not pending or generation != self._generation:
                return
            if not self._prefs.get()["auto"] or not self._listening() or self._clock() - pending[1] > STALE_S:
                self._pending = None
                return
            if self._ai.current() is not None:
                self._schedule(RETRY_S)
                return
            self._pending = None
        try:
            self._ai.send(pending[0], True)
        except AiError as e:
            if str(e) == BUSY:               # a typed question started in the meantime: answer this one right after it
                with self._lock:
                    self._pending = self._pending or pending
                    self._schedule(RETRY_S)
            else:
                log.warning("Automatic answer skipped: %s", e)
