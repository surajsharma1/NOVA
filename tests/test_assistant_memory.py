from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from assistant.memory import Memory
from assistant.reminders import Reminders, parse_reminder
from core.db import Database
from core.notes import NoteStore

NOW = datetime(2026, 11, 23, 8, 0, tzinfo=timezone.utc)
UTC = timezone.utc


# ---------- reminders: what and when ----------
@pytest.mark.parametrize("text,delta,what", [
    ("remind me in 10 minutes to call mom", timedelta(minutes=10), "call mom"),
    ("remind me in ten minutes to call mom", timedelta(minutes=10), "call mom"),
    ("remind me to call mom in 10 minutes", timedelta(minutes=10), "call mom"),
    ("remind me in an hour to stretch", timedelta(hours=1), "stretch"),
    ("remind me in half an hour to check the oven", timedelta(minutes=30), "check the oven"),
    ("remind me in 2 hours to leave", timedelta(hours=2), "leave"),
    ("remind me at 5 pm to submit the report", timedelta(hours=9), "submit the report"),
    ("remind me at 5:30 pm to submit the report", timedelta(hours=9, minutes=30), "submit the report"),
    ("remind me at 7 am to run", timedelta(hours=23), "run"),                      # already past today: tomorrow
    ("remind me tomorrow at 9 am to call the bank", timedelta(hours=25), "call the bank"),
    ("remind me to water the plants tomorrow", timedelta(hours=25), "water the plants"),
    ("remind me at 17:30 to leave", timedelta(hours=9, minutes=30), "leave"),
])
def test_parse_reminder(text, delta, what):
    due, got = parse_reminder(text, NOW, UTC)
    assert due == NOW + delta and got == what


@pytest.mark.parametrize("text", ["remind me to call mom", "remind me in 10 minutes", "what time is it", "remind me in 10 minutes to", "remind me in 99999 hours to x"])
def test_parse_reminder_needs_both_a_time_and_a_thing(text):
    assert parse_reminder(text, NOW, UTC) is None


def test_reminders_store_fires_each_once_and_in_order(tmp_path):
    r = Reminders(Database(tmp_path / "n.db"))
    r.add(NOW + timedelta(minutes=5), "second")
    r.add(NOW + timedelta(minutes=1), "first")
    r.add(NOW + timedelta(hours=1), "later")
    assert r.due(NOW) == []
    assert r.due(NOW + timedelta(minutes=10)) == ["first", "second"]
    assert r.due(NOW + timedelta(minutes=10)) == []                        # never twice
    assert [x["what"] for x in r.upcoming(NOW)] == ["later"]


def test_reminders_survive_a_restart(tmp_path):
    path = tmp_path / "n.db"
    Reminders(Database(path)).add(NOW + timedelta(minutes=5), "keep me")
    assert Reminders(Database(path)).due(NOW + timedelta(minutes=6)) == ["keep me"]


def test_reminder_text_is_bounded(tmp_path):
    r = Reminders(Database(tmp_path / "n.db"))
    r.add(NOW, "x" * 5000)
    assert len(r.due(NOW + timedelta(seconds=1))[0]) <= 300


# ---------- memory: notes found by meaning ----------
class WordEmbedder:
    """Deterministic stand-in: a sentence is a unit vector over a small vocabulary, so shared words mean similarity."""
    VOCAB = ["dentist", "appointment", "tuesday", "milk", "groceries", "wifi", "password", "router", "project", "deadline"]

    def available(self): return True

    def embed(self, texts):
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.lower().split():
                if w.strip(".,!?") in self.VOCAB:
                    out[i, self.VOCAB.index(w.strip(".,!?"))] += 1
            out[i, 100] = 0.01
            out[i] /= np.linalg.norm(out[i])
        return out


@pytest.fixture
def mem(tmp_path):
    db = Database(tmp_path / "n.db")
    return Memory(NoteStore(db), db, WordEmbedder()), NoteStore(db)


def test_remember_creates_a_note(mem):
    m, notes = mem
    note_id = m.remember("the dentist appointment is on Tuesday")
    n = notes.get(note_id)
    assert "dentist" in n["body"] and n["title"]


def test_recall_finds_by_meaning_not_just_exact_words(mem):
    m, notes = mem
    m.remember("the dentist appointment is on Tuesday")
    m.remember("buy milk and groceries")
    m.remember("the router password is hunter2")
    hit = m.recall("when is my dentist appointment")[0]
    assert "dentist" in hit["body"] and hit["score"] > 0.5
    assert m.recall("what is the wifi password")[0]["body"].startswith("the router password")
    assert m.recall("quantum chromodynamics") == []                       # nothing relevant: nothing invented


def test_recall_notices_edits_and_deletes(mem):
    m, notes = mem
    a = m.remember("buy milk")
    assert m.recall("groceries") == []
    notes.update(a, "shopping", "buy milk and groceries")
    assert m.recall("groceries")[0]["id"] == a
    notes.delete(a)
    assert m.recall("groceries") == []


def test_recall_falls_back_to_keywords_without_the_model(tmp_path):
    class NoModel:
        def available(self): return False
        def embed(self, t): raise AssertionError("must not be used")

    db = Database(tmp_path / "n.db")
    notes = NoteStore(db)
    m = Memory(notes, db, NoModel())
    m.remember("the dentist appointment is on Tuesday")
    assert m.recall("dentist")[0]["body"].startswith("the dentist")
    assert m.recall("zebra") == []


LATER = datetime(2026, 11, 23, 14, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("text,now,delta", [
    ("remind me at 5 to call mom", LATER, timedelta(hours=3)),             # 2 pm now: 5 means 5 pm
    ("remind me at 5 to call mom", NOW, timedelta(hours=9)),               # 8 am now: 5 pm is the next 5 o'clock
    ("remind me at 9 to stretch", LATER, timedelta(hours=7)),              # 2 pm now: 9 am is past, so the next 9 o'clock is 9 pm today
    ("remind me tomorrow at 3 to call", NOW, timedelta(hours=31)),         # a bare small hour tomorrow is the afternoon
    ("remind me tomorrow at 9 to call", NOW, timedelta(hours=25)),
])
def test_a_bare_hour_means_the_next_sensible_one(text, now, delta):
    due, _ = parse_reminder(text, now, UTC)
    assert due == now + delta


def test_two_workers_never_deliver_the_same_reminder_twice(tmp_path):
    import threading
    path = tmp_path / "n.db"
    a, b = Reminders(Database(path)), Reminders(Database(path))
    for i in range(30):
        a.add(NOW, f"r{i}")
    got, lock = [], threading.Lock()

    def worker(r):
        for _ in range(5):
            due = r.due(NOW + timedelta(minutes=1))
            with lock:
                got.extend(due)

    threads = [threading.Thread(target=worker, args=(r,)) for r in (a, b, a, b)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(got) == sorted(f"r{i}" for i in range(30))
