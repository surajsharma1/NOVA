"""The Assistant page talks to the same brain as the voice assistant: requests run on a worker thread, history is kept, a pending yes/no is reported."""
import threading
import time
from types import SimpleNamespace

import pytest

from core.assistant_chat import MAX_HISTORY, MAX_TEXT, AssistantChat
from core.bridge import ApiError


class Brain:
    def __init__(self, reply="done", ok=True, delay=0.0, ask=False):
        self.reply, self.ok, self.delay, self.asked, self.waiting = reply, ok, delay, [], ask

    def handle(self, text):
        self.asked.append(text)
        time.sleep(self.delay)
        if text == "boom":
            raise RuntimeError("kaboom")
        return SimpleNamespace(ok=self.ok, say=self.reply)

    def expecting(self):
        return self.waiting


def wait(chat, job, seconds=2.0):
    end = time.time() + seconds
    while time.time() < end:
        r = chat.poll(job)
        if r["status"] != "running":
            return r
        time.sleep(0.01)
    raise AssertionError("still running")


def test_a_request_runs_on_a_worker_and_the_answer_is_polled():
    chat = AssistantChat(Brain("You have 3 notes.", delay=0.05))
    job = chat.send("list my notes")
    assert chat.poll(job)["status"] == "running"
    r = wait(chat, job)
    assert r == {"status": "done", "ok": True, "say": "You have 3 notes.", "confirm": False, "steps": [], "draft": None}      # no steps or draft for a stand-in brain


def test_history_keeps_both_sides_in_order_and_clear_empties_it():
    chat = AssistantChat(Brain("ok"))
    wait(chat, chat.send("one"))
    wait(chat, chat.send("two"))
    assert [(m["role"], m["text"]) for m in chat.history()] == [("user", "one"), ("assistant", "ok"), ("user", "two"), ("assistant", "ok")]
    chat.clear()
    assert chat.history() == []


def test_a_waiting_yes_or_no_is_reported_so_the_page_can_show_buttons():
    chat = AssistantChat(Brain("Shall I delete it?", ask=True))
    r = wait(chat, chat.send("delete the note"))
    assert r["confirm"] is True and chat.state() == {"confirm": True, "busy": False}


def test_a_failing_brain_gives_a_plain_sentence_not_a_traceback():
    chat = AssistantChat(Brain())
    r = wait(chat, chat.send("boom"))
    assert r["ok"] is False and "kaboom" not in r["say"] and r["say"]


def test_empty_overlong_and_concurrent_requests_are_refused_clearly():
    chat = AssistantChat(Brain(delay=0.3))
    with pytest.raises(ApiError):
        chat.send("   ")
    with pytest.raises(ApiError):
        chat.send("x" * (MAX_TEXT + 1))
    first = chat.send("slow")
    with pytest.raises(ApiError, match="still working"):
        chat.send("again")
    wait(chat, first)


def test_history_is_capped_and_an_unknown_job_is_reported():
    chat = AssistantChat(Brain("k"))
    for i in range(MAX_HISTORY):
        wait(chat, chat.send(f"q{i}"))
    assert len(chat.history()) == MAX_HISTORY
    assert chat.poll(999)["status"] == "unknown"


def test_no_brain_means_a_clear_message():
    chat = AssistantChat(None)
    r = wait(chat, chat.send("hello"))
    assert r["ok"] is False and "isn't available" in r["say"]


def test_the_page_reaches_the_chat_through_the_dispatcher_and_a_locked_nova_refuses():
    from core.assistant_chat import register
    from core.bridge import Dispatcher
    d = Dispatcher()
    register(d, AssistantChat(Brain("hi there")))
    sent = d.call("assistant.send", {"text": "hello"})
    assert sent["ok"]
    for _ in range(100):
        polled = d.call("assistant.poll", {"jobId": sent["data"]["jobId"]})
        if polled["data"]["status"] == "done":
            break
        time.sleep(0.01)
    assert polled["data"]["say"] == "hi there"
    assert [m["text"] for m in d.call("assistant.history", {})["data"]] == ["hello", "hi there"]
    assert d.call("assistant.send", {"text": ""}) == {"ok": False, "error": "Type something first."}
    d.gate = lambda method: "NOVA is locked."
    assert d.call("assistant.send", {"text": "hi"}, external=True)["locked"] is True
