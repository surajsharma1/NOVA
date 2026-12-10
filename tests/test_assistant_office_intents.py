from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from assistant.actions import Actions
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant.embed import Embedder, model_dir
from assistant.intents import parse
from assistant.semantic import SemanticRouter
from core.mail_oauth import MailError


@pytest.mark.parametrize("phrase,name,args", [
    ("what's on my calendar today", "agenda", {"day": "today"}),
    ("what meetings do I have tomorrow", "agenda", {"day": "tomorrow"}),
    ("when is my next meeting", "agenda", {"day": "next"}),
    ("show my schedule for this week", "agenda", {"day": "week"}),
    ("do I have any appointments", "agenda", {"day": "today"}),
    ("any new email", "unread_mail", {}),
    ("check my inbox", "unread_mail", {}),
    ("read my emails", "unread_mail", {}),
    ("do I have unread messages", "unread_mail", {}),
    ("what are my tasks", "list_tasks", {}),
    ("what's on my to do list", "list_tasks", {}),
    ("add a task to call the plumber", "add_task", {"title": "call the plumber"}),
    ("add buy milk to my to-do list", "add_task", {"title": "buy milk"}),
    ("remember that the wifi password is on the fridge", "remember", {"text": "the wifi password is on the fridge"}),
    ("what did I note about the dentist", "recall", {"query": "the dentist"}),
    ("recall the router password", "recall", {"query": "the router password"}),
    ("remind me in ten minutes to call mom", "remind", {"text": "remind me in ten minutes to call mom"}),
])
def test_phrases(phrase, name, args):
    i = parse(phrase)
    assert i.name == name and {k: i.args[k] for k in args} == args


@pytest.mark.parametrize("phrase,name", [
    ("open calendar", "open_app"), ("open my email", "open_app"), ("write an email to Tarun saying hi", "email"),
    ("email Tarun", "email"), ("open the task manager", "open_app"), ("close the calendar", "close_app"),
    ("message Tarun saying I'll be late", "message"), ("what time is it", "time"),
])
def test_existing_commands_are_not_stolen(phrase, name):
    assert parse(phrase).name == name


class FakeOffice:
    def agenda(self, day): return f"agenda {day}"
    def unread(self, since=""): return "unread"
    def tasks(self): return "tasks"
    def add_task(self, title):
        if title == "boom":
            raise MailError("Sign in to Google first")
        return f"Added {title}"


class FakeMemory:
    def __init__(self): self.saved = []
    def remember(self, text): self.saved.append(text)
    def recall(self, q): return [{"title": "Voice note: dentist", "body": "dentist is on Tuesday", "score": .9}] if "dentist" in q else []


class FakeReminders:
    def __init__(self): self.rows = []
    def add(self, due, what): self.rows.append((due, what))
    def due(self, now): return ["call mom"]


NOW = datetime(2026, 11, 23, 8, 0, tzinfo=timezone.utc)


def actions(**kw):
    return Actions(AppIndex([]), now=lambda: NOW, **kw)


def test_actions_speak_the_office_results():
    a = actions(office=FakeOffice())
    assert a.agenda("tomorrow").say == "agenda tomorrow" and a.unread_mail().say == "unread" and a.list_tasks().say == "tasks"
    assert a.add_task("x").say == "Added x"
    r = a.add_task("boom")
    assert not r.ok and r.say == "Sign in to Google first"


def test_actions_without_services_explain_themselves():
    a = actions()
    for r in (a.agenda("today"), a.remember("x"), a.recall("x"), a.remind("remind me in 5 minutes to x")):
        assert not r.ok and "only work inside the NOVA app" in r.say
    assert a.due_reminders() == []


def test_remember_recall_remind():
    mem, rem = FakeMemory(), FakeReminders()
    a = actions(memory=mem, reminders=rem)
    assert a.remember("buy milk").say == "Okay, I'll remember that" and mem.saved == ["buy milk"]
    assert "dentist is on Tuesday" in a.recall("dentist").say
    assert a.recall("zebra").say == "I couldn't find a note about that"
    r = a.remind("remind me in ten minutes to call mom")
    assert r.ok and "call mom" in r.say and rem.rows == [(NOW + timedelta(minutes=10), "call mom")]
    assert not a.remind("remind me to call mom").ok
    assert a.due_reminders() == ["call mom"]


def test_the_assistant_dispatches_the_new_intents():
    brain = Assistant(actions(office=FakeOffice(), memory=FakeMemory(), reminders=FakeReminders()))
    assert brain.handle("what's on my calendar tomorrow").say == "agenda tomorrow"
    assert brain.handle("any new email").say == "unread"
    assert brain.handle("add a task to call the plumber").say == "Added call the plumber"
    assert brain.handle("remember that the cat needs food").say == "Okay, I'll remember that"
    assert brain.due_reminders() == ["call mom"]


# ---------- meaning-based routing ----------
class FakeRouterEmbedder:
    def __init__(self, available=True): self._a = available
    def available(self): return self._a
    def embed(self, texts):
        import numpy as np
        out = np.zeros((len(texts), 4), dtype=np.float32)
        for i, t in enumerate(texts):
            t = t.lower()
            out[i, 0] = any(w in t for w in ("calendar", "meeting", "schedule", "free", "appointment", "happening", "afternoon"))
            out[i, 1] = any(w in t for w in ("mail", "inbox", "message"))
            out[i, 2] = any(w in t for w in ("task", "to do", "need to do", "get done"))
            out[i, 3] = 0.05
            out[i] /= np.linalg.norm(out[i])
        return out


def test_semantic_router_routes_clear_meanings_and_ignores_the_rest():
    r = SemanticRouter(FakeRouterEmbedder())
    assert r.route("am I free tomorrow afternoon").name == "agenda" and r.route("am I free tomorrow afternoon").args["day"] == "tomorrow"
    assert r.route("anything in my mailbox").name == "unread_mail"
    assert r.route("play some jazz") is None
    assert SemanticRouter(FakeRouterEmbedder(False)).route("am I free tomorrow") is None
    assert r.route("word " * 40) is None


def test_unknown_requests_are_routed_by_meaning_before_the_ai():
    spy = SimpleNamespace(agenda=lambda day: SimpleNamespace(ok=True, say=f"agenda {day}"), web_search=lambda q: SimpleNamespace(ok=True, say="searched"))
    brain = Assistant(spy, semantic=SemanticRouter(FakeRouterEmbedder()))
    assert brain.handle("am I free this afternoon").say == "agenda today"


real = pytest.mark.skipif(not (model_dir() / "model_quantized.onnx").is_file(), reason="MiniLM model not installed")


@real
@pytest.mark.parametrize("phrase,expect", [
    ("am I free this afternoon", "agenda"), ("what's happening tomorrow", "agenda"), ("anything new in my mailbox", "unread_mail"),
    ("what should I get done today", "list_tasks"), ("play some jazz", None), ("what's the capital of France", None), ("turn the volume down a bit", None),
])
def test_the_real_model_routes_correctly(phrase, expect):
    got = SemanticRouter(Embedder()).route(phrase)
    assert (got.name if got else None) == expect
