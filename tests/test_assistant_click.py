from types import SimpleNamespace

import pytest

from assistant.actions import Actions
from assistant.apps import AppIndex
from assistant.intents import parse
from assistant.screen import Hit
from assistant.tools import Toolbox
from core.remotekeys import KeyboardUnavailable


class Pointer:
    def __init__(self, permission=True, fail=None):
        self.permission, self.fail, self.clicks = permission, fail, []

    def has_permission(self):
        return self.permission

    def click_at(self, x, y, w, h):
        if self.fail:
            raise KeyboardUnavailable(self.fail)
        self.clicks.append((x, y, w, h))


class Screen:
    """A 2880x1620 screenshot of a 1920x1080 (scaled) desktop."""
    def __init__(self, hit=True, err="I couldn't see save on the screen"):
        self.hit, self.err, self.marked, self.located = hit, err, [], []

    def __init_label(self):
        return getattr(self, "label", "Save")

    def locate(self, target, strict=False):
        self.located.append(target)
        self.strict = strict
        return (Hit(self.__init_label(), 1440, 810, 2880, 1620, (1400, 790, 80, 40)), "") if self.hit else (None, self.err)

    def show_mark(self, hit):
        self.marked.append(hit)


def tb(pointer=None, screen=None, info=(1920, 1080, 1)):
    pointer = pointer or Pointer()
    actions = SimpleNamespace(_screen=screen if screen is not None else Screen(), _index=None)
    return Toolbox(actions, keyboard=pointer, sleep=lambda s: None, screen_info=lambda: info), pointer, actions._screen


def test_click_on_finds_the_words_circles_them_and_clicks_in_logical_pixels():
    t, pointer, screen = tb()
    r = t.call("click_on", {"target": "the save button"})
    assert r.ok and "Save" in r.text
    assert screen.located == ["save"] and len(screen.marked) == 1
    assert pointer.clicks == [(960.0, 540.0, 1920, 1080)]                  # centre of the 2880x1620 shot -> centre of the 1920x1080 desktop


def test_click_on_says_so_when_it_cannot_see_the_target_and_clicks_nothing():
    t, pointer, _ = tb(screen=Screen(hit=False))
    r = t.call("click_on", {"target": "save"})
    assert not r.ok and "couldn't see" in r.text and pointer.clicks == []


@pytest.mark.parametrize("label", ["delete", "the delete button", "Pay now", "send", "uninstall", "empty trash", "log out", "format disk", "submit order", "shut down"])
def test_click_on_will_not_press_destructive_or_irreversible_labels(label):
    t, pointer, screen = tb()
    r = t.call("click_on", {"target": label})
    assert not r.ok and "won't click" in r.text and pointer.clicks == [] and screen.located == []


def test_click_on_needs_the_pointer_permission_first():
    t, pointer, screen = tb(pointer=Pointer(permission=False))
    r = t.call("click_on", {"target": "save"})
    assert not r.ok and "permission" in r.text and pointer.clicks == [] and screen.located == []


def test_click_on_reports_a_desktop_that_refuses():
    t, pointer, _ = tb(pointer=Pointer(fail="Keyboard control was not allowed"))
    r = t.call("click_on", {"target": "save"})
    assert not r.ok and r.text == "Keyboard control was not allowed"


def test_click_on_outside_the_nova_app_has_no_screen_guide():
    t = Toolbox(SimpleNamespace(_screen=None, _index=None), keyboard=Pointer(), sleep=lambda s: None)
    r = t.call("click_on", {"target": "save"})
    assert not r.ok and "inside the NOVA app" in r.text


@pytest.mark.parametrize("phrase,target", [("click on the save button", "save"), ("click save", "save"), ("tap the settings icon", "settings"), ("click the file menu", "file"),
                                           ("press the ok button", "ok"), ("left click on downloads", "downloads")])
def test_spoken_clicks_become_click_on(phrase, target):
    i = parse(phrase)
    assert i.name == "click_on" and i.args["target"] == target


@pytest.mark.parametrize("phrase", ["press enter", "press control t", "press the space bar", "click", "open the file menu", "where is the save button"])
def test_other_phrases_are_not_clicks(phrase):
    assert parse(phrase).name != "click_on"


@pytest.mark.parametrize("label", ["deleting", "Deleted", "sending", "sent", "payment", "Remove", "Allow", "grant access", "Install", "Sign in", "unsubscribe", "Log Out", "ｄｅｌｅｔｅ"])
def test_the_deny_list_works_on_word_stems_and_unicode_lookalikes(label):
    from assistant.tools import is_dangerous_click
    assert is_dangerous_click(label)


@pytest.mark.parametrize("label", ["save", "settings", "downloads", "file", "new tab", "bookmarks", "search"])
def test_ordinary_labels_are_clickable(label):
    from assistant.tools import is_dangerous_click
    assert not is_dangerous_click(label)


def test_a_harmless_request_that_the_screen_reader_matches_to_a_dangerous_label_is_refused():
    screen = Screen()
    screen.label = "Send"                                  # asked for "end", OCR found "Send"
    t, pointer, _ = tb(screen=screen)
    r = t.call("click_on", {"target": "end"})
    assert not r.ok and "won't do that" in r.text and pointer.clicks == [] and screen.marked == []


def test_clicks_use_the_strict_matching_level():
    t, _, screen = tb()
    t.call("click_on", {"target": "save"})
    assert screen.strict is True


def test_more_than_one_screen_is_refused_because_the_coordinates_would_be_wrong():
    t, pointer, screen = tb(info=(1920, 1080, 2))
    r = t.call("click_on", {"target": "save"})
    assert not r.ok and "one screen" in r.text and pointer.clicks == [] and screen.located == []


@pytest.mark.parametrize("phrase", ["press the play button", "press the power button", "click the first result", "tap volume"])
def test_media_system_and_search_phrases_keep_their_own_rules(phrase):
    assert parse(phrase).name != "click_on"
