from types import SimpleNamespace

import pytest

from assistant.actions import Actions
from assistant.apps import AppIndex
from assistant.core import Assistant
from assistant.intents import parse
from assistant.tools import Toolbox
from assistant.windows import Win
from core.remotekeys import (CTRL, KEYS, SHIFT, KeyboardUnavailable, PortalKeyboard, keysym_for_char, parse_combo, text_events)


# ===================== keys =====================
@pytest.mark.parametrize("ch,sym", [("a", 0x61), ("A", 0x41), (" ", 0x20), ("!", 0x21), ("~", 0x7E), ("é", 0xE9), ("\n", 0xFF0D), ("\t", 0xFF09), ("€", 0x01000000 + 0x20AC),
                                    ("नमस्ते"[0], 0x01000000 + ord("न")), ("😀", 0x01000000 + 0x1F600)])
def test_every_character_has_a_keysym(ch, sym):
    assert keysym_for_char(ch) == sym


@pytest.mark.parametrize("ch", ["\x00", "\x07", "\x1b", "\x7f", "\x85"])
def test_control_characters_are_never_typed(ch):
    assert keysym_for_char(ch) is None and text_events(f"a{ch}b") == [(0x61, False), (0x62, False)]


def test_capitals_and_shifted_symbols_hold_shift():
    assert text_events("Hi!") == [(0x48, True), (0x69, False), (0x21, True)]
    assert all(shift for sym, shift in text_events("@#$%^&*()_+{}|:\"<>?~"))
    assert not any(shift for sym, shift in text_events("abc123 -=[];',./`\\"))


@pytest.mark.parametrize("spec,mods,key", [("ctrl+shift+t", [CTRL, SHIFT], ord("t")), ("control and t", [CTRL], ord("t")), ("enter", [], KEYS["enter"]), ("alt left", [0xFFE9], KEYS["left"]),
                                           ("F5", [], KEYS["f5"]), ("super", [], None) if False else ("ctrl+a", [CTRL], ord("a")), ("shift tab", [SHIFT], KEYS["tab"]), ("space", [], 0x20)])
def test_key_combinations_are_parsed(spec, mods, key):
    assert parse_combo(spec) == (mods, key)


@pytest.mark.parametrize("spec", ["", "ctrl+alt+delete", "ctrl+alt+backspace", "control alt f2", "banana t", "ctrl+", "ctrl shift alt super x y z", "ctrl+é"])
def test_unknown_or_dangerous_combinations_are_refused_with_a_sentence(spec):
    with pytest.raises(ValueError):
        parse_combo(spec)


def test_function_keys_have_the_right_codes():
    assert KEYS["f1"] == 0xFFBE and KEYS["f12"] == 0xFFC9


# ---- the portal conversation ----
def portal(tmp_path, monkeypatch, token=True):
    class Fake:
        def __init__(self): self.calls, self.closed = [], False
        def __call__(self): return self
        def send_and_get_reply(self, msg): self.calls.append(msg)
        def close(self): self.closed = True
    fake = Fake()
    if token:
        (tmp_path / "token").write_text("T")
    kb = PortalKeyboard(connect=fake, token_file=tmp_path / "token")
    answers = iter([(0, {"session_handle": ("s", "/s")}), (0, {}), (0, {})])
    monkeypatch.setattr(kb, "_request", lambda conn, method, sig, body, timeout: next(answers))
    monkeypatch.setattr("core.remotekeys.new_method_call", lambda addr, method, sig=None, body=None: (method, body))
    return kb, fake


def keys_sent(fake):
    return [(c[1][2], c[1][3]) for c in fake.calls if c[0] == "NotifyKeyboardKeysym"]


def test_typing_sends_each_key_down_and_up_with_shift_around_capitals(tmp_path, monkeypatch):
    kb, fake = portal(tmp_path, monkeypatch)
    assert kb.type_text("Hi", pause=lambda s: None) == 2
    assert keys_sent(fake) == [(SHIFT, 1), (0x48, 1), (0x48, 0), (SHIFT, 0), (0x69, 1), (0x69, 0)]
    assert fake.calls[-1][0] == "Close" and fake.closed


def test_a_combination_presses_modifiers_first_and_releases_them_last(tmp_path, monkeypatch):
    kb, fake = portal(tmp_path, monkeypatch)
    kb.press_keys("ctrl+shift+t", pause=lambda s: None)
    assert keys_sent(fake) == [(CTRL, 1), (SHIFT, 1), (ord("t"), 1), (ord("t"), 0), (SHIFT, 0), (CTRL, 0)]


def test_typing_nothing_or_over_the_limit_is_handled(tmp_path, monkeypatch):
    kb, fake = portal(tmp_path, monkeypatch)
    with pytest.raises(KeyboardUnavailable, match="nothing to type"):
        kb.type_text("\x00\x07")
    assert keys_sent(fake) == []
    kb2, fake2 = portal(tmp_path, monkeypatch)
    assert kb2.type_text("a" * 5000, pause=lambda s: None) == 2000


def test_a_denied_permission_types_nothing(tmp_path, monkeypatch):
    kb, fake = portal(tmp_path, monkeypatch)
    answers = iter([(0, {"session_handle": ("s", "/s")}), (0, {}), (1, {})])
    monkeypatch.setattr(kb, "_request", lambda conn, method, sig, body, timeout: next(answers))
    with pytest.raises(KeyboardUnavailable, match="not allowed"):
        kb.type_text("hello")
    assert keys_sent(fake) == []


# ===================== the tools =====================
class Keyboard:
    def __init__(self, permission=True, fail=None): self.permission, self.fail, self.typed, self.pressed = permission, fail, [], []
    def has_permission(self): return self.permission
    def type_text(self, text):
        if self.fail: raise KeyboardUnavailable(self.fail)
        self.typed.append(text); return len(text)
    def press_keys(self, spec):
        if self.fail: raise KeyboardUnavailable(self.fail)
        self.pressed.append(spec)


class FakeWindows:
    def __init__(self, active=True, present=True): self.active, self.present, self.focused = active, present, 0
    def find(self, q, wins=None): return Win("{aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa}", "t", q.title(), self.active, False) if self.present else None
    def list_windows(self): return [Win("{aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa}", "t", "Kate", self.active, False)] if self.present else []
    def focus(self, win): self.focused += 1; self.active = True; return True


class Acts:
    def __init__(self, index=None): self._index, self.calls = index, []
    def open_app(self, app): self.calls.append(("open_app", app)); return SimpleNamespace(ok=True, say=f"Opening {app}")


def tb(keyboard=None, windows=None, tmp_path=None, **kw):
    kb = keyboard or Keyboard()
    return Toolbox(Acts(SimpleNamespace(find=lambda q: SimpleNamespace(name=q) if q != "morning" else None)), windows=windows, keyboard=kb, home=tmp_path, sleep=lambda s: None, **kw), kb


def test_typing_goes_to_the_focused_app_when_none_is_named(tmp_path):
    t, kb = tb(tmp_path=tmp_path)
    r = t.call("type_text", {"text": "hello world"})
    assert r.ok and r.text == "Typed 11 characters" and kb.typed == ["hello world"] and kb.pressed == []


def test_enter_can_follow_the_text(tmp_path):
    t, kb = tb(tmp_path=tmp_path)
    r = t.call("type_text", {"text": "ls -la", "enter": True})
    assert r.text == "Typed 6 characters and pressed Enter" and kb.typed == ["ls -la"] and kb.pressed == ["enter"]


def test_a_named_app_is_brought_to_the_front_before_anything_is_typed(tmp_path):
    t, kb = tb(windows=FakeWindows(active=False), tmp_path=tmp_path)
    r = t.call("type_text", {"text": "hi", "app": "kate"})
    assert r.ok and r.text == "Typed 2 characters in kate" and kb.typed == ["hi"] and t._windows.focused >= 1


def test_a_named_app_that_is_not_open_is_opened_first(tmp_path):
    w = FakeWindows(present=False)
    t, kb = tb(windows=w, tmp_path=tmp_path)
    def appears(*a, **k): w.present, w.active = True, True; return SimpleNamespace(ok=True, text="Opening kate")
    t._delegate = appears
    assert t.call("type_text", {"text": "hi", "app": "kate"}).ok and kb.typed == ["hi"]


def test_if_the_app_never_comes_to_the_front_nothing_is_typed(tmp_path):
    class Stubborn(FakeWindows):
        def focus(self, win): self.focused += 1; return True            # never becomes active
    clock = [0.0]
    t, kb = tb(windows=Stubborn(active=False), tmp_path=tmp_path)
    t._clock, t._sleep = lambda: clock[0], lambda s: clock.__setitem__(0, clock[0] + s)
    r = t.call("type_text", {"text": "hi", "app": "kate"})
    assert not r.ok and "couldn't bring" in r.text and kb.typed == []


def test_text_that_only_sounds_like_it_names_an_app_is_typed_whole(tmp_path):
    t, kb = tb(tmp_path=tmp_path)
    assert t.call("type_text", {"text": "check", "app": "morning"}).ok and kb.typed == ["check in morning"]


def test_without_the_keyboard_permission_nothing_is_typed_and_you_are_told_how(tmp_path):
    t, kb = tb(Keyboard(permission=False), tmp_path=tmp_path)
    r = t.call("type_text", {"text": "hi"})
    assert not r.ok and "--grant-keyboard" in r.text and kb.typed == []
    assert "--grant-keyboard" in t.call("press_keys", {"keys": "enter"}).text and kb.pressed == []


@pytest.mark.parametrize("args", [{"text": ""}, {"text": "  \n "}, {"text": "x" * 2500}])
def test_empty_or_oversized_text_is_refused(tmp_path, args):
    t, kb = tb(tmp_path=tmp_path)
    assert not t.call("type_text", args).ok and kb.typed == []


def test_a_keyboard_failure_is_reported_in_words(tmp_path):
    t, kb = tb(Keyboard(fail="Keyboard control was not allowed"), tmp_path=tmp_path)
    assert t.call("type_text", {"text": "hi"}).text == "Keyboard control was not allowed" and t.call("press_keys", {"keys": "enter"}).text == "Keyboard control was not allowed"


def test_key_presses(tmp_path):
    t, kb = tb(tmp_path=tmp_path)
    assert t.call("press_keys", {"keys": "ctrl+t"}).text == "Pressed ctrl+t" and kb.pressed == ["ctrl+t"]


def test_an_unknown_key_is_explained_not_pressed(tmp_path):
    class Real(Keyboard):
        def press_keys(self, spec): parse_combo(spec)
    t, kb = tb(Real(), tmp_path=tmp_path)
    assert t.call("press_keys", {"keys": "ctrl+alt+delete"}).text.startswith("I won't press")


def test_the_typing_tools_are_change_tools_so_the_ai_cannot_use_them_after_reading_a_web_page(tmp_path):
    t, _ = tb(tmp_path=tmp_path)
    assert t.risk("type_text") == "confirm" and t.risk("press_keys") == "confirm"


# ===================== spoken requests =====================
@pytest.mark.parametrize("phrase,name,args", [
    ("type hello world", "type_text", {"text": "hello world", "enter": False, "app": ""}),
    ("type hello world in kate", "type_text", {"text": "hello world", "enter": False, "app": "kate"}),
    ("open kate and type hello there", "type_text", {"text": "hello there", "enter": False, "app": "kate"}),
    ("open konsole and type ls -la and press enter", "type_text", {"text": "ls -la", "enter": True, "app": "konsole"}),
    ("type ls -la and press enter", "type_text", {"text": "ls -la", "enter": True, "app": ""}),
    ("press enter", "press_keys", {"keys": "enter"}), ("press control t", "press_keys", {"keys": "control t"}), ("press alt and left", "press_keys", {"keys": "alt + left"}),
    ("press the space bar", "press_keys", {"keys": "space"}),
    ("open konsole and run htop", "run_command", {"command": "htop", "admin": False, "terminal": True}),
])
def test_typing_requests_are_understood(phrase, name, args):
    i = parse(phrase)
    assert i.name == name and dict(i.args) == args


@pytest.mark.parametrize("phrase", ["write a story about dogs", "open firefox", "press the button", "what do you type with"])
def test_other_requests_are_not_typing(phrase):
    assert parse(phrase).name not in ("type_text", "press_keys")


def test_the_original_capitals_and_punctuation_are_typed():
    assert dict(parse("Type Hello, World! in Kate").args)["text"] == "Hello, World!"


def test_spoken_typing_runs_without_asking(tmp_path):
    t, kb = tb(tmp_path=tmp_path)
    assert Assistant(t._actions, tools=t).handle("type hello world").ok and kb.typed == ["hello world"]
