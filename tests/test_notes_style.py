import pytest

from core.db import Database
from core.notes_style import DEFAULT, NotesStyle
from core.settings import Settings


@pytest.fixture
def style():
    return NotesStyle(Settings(Database(":memory:")))


def test_defaults_and_persistence(style):
    assert style.get() == DEFAULT
    style.set({"font": "serif", "size": 18})
    assert style.get()["font"] == "serif" and style.get()["size"] == 18 and style.get()["width"] == "normal"


@pytest.mark.parametrize("bad", [{"font": "comic"}, {"size": 4}, {"size": True}, {"lineHeight": 9}, {"width": "huge"},
                                 {"custom": 'x"; background:url(http://e)'}, {"view": "other"}])
def test_rejects_values_outside_the_allowed_set(style, bad):
    with pytest.raises(ValueError):
        style.set(bad)
    assert style.get() == DEFAULT


def test_unknown_keys_ignored_and_corrupt_setting_falls_back(style):
    style.set({"nonsense": 1})
    style._s.set("notes_style", "{not json")
    assert style.get() == DEFAULT


def test_api_endpoints():
    from core.api import build_dispatcher
    api = build_dispatcher(Database(":memory:"))
    assert api.call("notes.style", {})["data"]["font"] == "sans"
    assert api.call("notes.setStyle", {"font": "mono"})["data"]["font"] == "mono"
    r = api.call("notes.setStyle", {"size": 999})
    assert r["ok"] is False and "size" in r["error"]
