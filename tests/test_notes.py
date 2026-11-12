import time

import pytest

from core.db import Database
from core.notes import MAX_TITLE, NoteStore, NotesModel


@pytest.fixture
def store():
    return NoteStore(Database(":memory:"))


def test_create_get_update(store):
    i = store.create("Hi", "body")
    assert store.get(i)["title"] == "Hi"
    store.update(i, "New", "text")
    n = store.get(i)
    assert (n["title"], n["body"]) == ("New", "text")
    assert n["updated_at"] >= n["created_at"]


def test_pin_orders_first(store):
    a = store.create("a")
    time.sleep(0.01)
    b = store.create("b")
    assert [n["id"] for n in store.list()] == [b, a]
    store.set_pinned(a, True)
    assert [n["id"] for n in store.list()] == [a, b]


def test_search_title_body_and_wildcards(store):
    store.create("Groceries", "milk")
    store.create("Work", "100% done")
    assert len(store.list("milk")) == 1
    assert len(store.list("groc")) == 1
    assert len(store.list("100%")) == 1
    assert len(store.list("%")) == 1          # literal %, not a wildcard
    assert len(store.list("zzz")) == 0


def test_delete(store):
    i = store.create("x")
    store.delete(i)
    assert store.get(i) is None


def test_title_is_capped(store):
    i = store.create("t" * 5000)
    assert len(store.get(i)["title"]) == MAX_TITLE


def test_model_roles_and_slots(store):
    m = NotesModel(store)
    i = m.newNote()
    m.save(i, "Title", "some   body\ntext")
    assert m.rowCount() == 1
    idx = m.index(0)
    assert m.data(idx, m.ROLES and next(k for k, v in m.ROLES.items() if v == b"preview")) == "some body text"
    m.togglePin(i)
    assert m.load(i)["pinned"] is True
    m.setQuery("nomatch")
    assert m.rowCount() == 0
    m.setQuery("")
    m.remove(i)
    assert m.rowCount() == 0
