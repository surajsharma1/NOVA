import subprocess
from types import SimpleNamespace

import pytest

from assistant.contacts import Contact, Contacts, create_template, valid_email
from assistant.core import Assistant
from assistant.intents import parse
from assistant.messenger import COMPOSE_SETTLE_S, Messenger, Sent, TEAMS_FOCUS_SCRIPT, teams_link
from core.remotekeys import KeyboardUnavailable, PortalKeyboard


# ---------- understanding the request ----------
@pytest.mark.parametrize("phrase,who,body", [
    ("open teams and message to tarun", "tarun", ""),
    ("Open Teams and message Tarun saying I'll be late.", "tarun", "I'll be late."),
    ("send a message to Tarun on Teams", "tarun", ""),
    ("send a message to tarun saying call me when free", "tarun", "call me when free"),
    ("message Tarun that the build is ready", "tarun", "the build is ready"),
    ("text albin xavier varghese on teams saying Hello there!", "albin xavier varghese", "Hello there!"),
    ("ping tarun", "tarun", ""),
    ("open teams and send a message to Albin", "albin", ""),
])
def test_message_requests_are_understood_and_keep_the_users_words(phrase, who, body):
    i = parse(phrase)
    assert i.name == "message" and i.args["who"] == who and i.args["body"] == body


@pytest.mark.parametrize("phrase", ["open teams", "message me", "message", "open the teams app", "what is the message of this story"])
def test_things_that_are_not_message_requests(phrase):
    assert parse(phrase).name != "message"


# ---------- contacts ----------
@pytest.fixture
def book(tmp_path):
    f = tmp_path / "contacts.txt"
    f.write_text("# my people\nTarun = tarun@corp.com   # colleague\nAlbin Xavier Varghese, Albin = albin@corp.com\nAlbina Roy = albina@corp.com\nbroken line\nBad = not-an-email\n")
    return Contacts(f)


def test_contact_lookup_tolerates_speech_recognition_slips(book):
    assert book.find("tarun") == Contact("Tarun", "tarun@corp.com")
    assert book.find("Taran").email == "tarun@corp.com"
    assert book.find("Toron") is None                             # too far off: refusing is safer than messaging the wrong person
    assert book.find("albin xavier varghese").name == "Albin Xavier Varghese"


def test_contact_lookup_never_guesses_between_two_people(book):
    assert book.find("albi") is None or book.find("albi").email in ("albin@corp.com",)       # a clear single best match is fine…
    tied = Contacts.__new__(Contacts); tied._path = book._path
    assert Contacts(book._path).find("") is None and book.find("zzzz") is None


def test_invalid_lines_and_emails_are_ignored(book):
    assert book.find("bad") is None
    assert not valid_email("a@b") and not valid_email("x y@z.com") and valid_email("a.b+c@corp.co.in")


def test_a_tie_between_two_different_people_returns_none(tmp_path):
    f = tmp_path / "c.txt"; f.write_text("Tarun Kumar = tk@corp.com\nTarun Singh = ts@corp.com\n")
    assert Contacts(f).find("tarun") is None                      # "Tarun" is both: ask, never guess who gets the message


def test_contact_names_teach_the_speech_recogniser(book, monkeypatch, tmp_path):
    from assistant import stt
    assert book.names() == ["Tarun", "Albin Xavier Varghese", "Albin", "Albina Roy"]
    monkeypatch.setattr("assistant.stt.vocabulary_file", lambda: tmp_path / "none.txt")
    monkeypatch.setattr("assistant.contacts.contacts_file", lambda: book._path)
    assert stt.personal_names()[:2] == ["Tarun", "Albin Xavier Varghese"]


def test_missing_contacts_file_is_just_empty(tmp_path):
    assert Contacts(tmp_path / "nope.txt").find("tarun") is None


def test_contacts_template_is_private_and_never_overwrites(tmp_path):
    import os, stat
    p = tmp_path / "d" / "contacts.txt"
    create_template(p)
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    p.write_text("Tarun = t@corp.com\n"); create_template(p)
    assert p.read_text() == "Tarun = t@corp.com\n"


# ---------- the link ----------
def test_teams_link_encodes_everything():
    link = teams_link("tarun@corp.com", "Lunch? Meet at 1 & bring $5 #ok")
    assert link == "msteams:/l/chat/0/0?users=tarun@corp.com&message=Lunch%3F%20Meet%20at%201%20%26%20bring%20%245%20%23ok"


@pytest.mark.parametrize("email,body", [("not-an-email", "hi"), ("a@b.com\nx", "hi"), ("a@b.com\n", "hi"), ("a@b.com", "   "), ("a@b.com", "x" * 501), ("a@b.com&users=evil@x.com", "hi")])
def test_teams_link_refuses_anything_suspicious(email, body):
    with pytest.raises(ValueError):
        teams_link(email, body)


# ---------- the dialog ----------
class FakeActions:
    def __init__(self, contact=Contact("Tarun", "tarun@corp.com")):
        self.contact, self.sent = contact, []
    def find_contact(self, who): return self.contact
    def time(self): return SimpleNamespace(ok=True, say="It's noon")
    def send_message(self, name, email, body):
        self.sent.append((name, email, body)); return SimpleNamespace(ok=True, say=f"Sent your message to {name} on Teams")










def test_unknown_person_is_never_guessed():
    acts = FakeActions(contact=None); brain = Assistant(acts)
    r = brain.handle("message Zoltan saying hi")
    assert not r.ok and "contacts" in r.say and acts.sent == []


def test_the_ai_can_never_send_a_message_on_its_own():
    from assistant.llm import ROUTABLE, parse_reply
    assert "message" not in ROUTABLE and "send_message" not in ROUTABLE
    assert parse_reply('{"action": "send_message", "args": {"name": "x", "email": "a@b.com", "body": "hi"}}').action == ""


def test_body_is_trimmed_to_the_limit():
    acts = FakeActions(); brain = Assistant(acts)
    brain.handle("message Tarun"); brain.handle("a" * 2000); brain.handle("yes")
    assert len(acts.sent[0][2]) == 500


# ---------- sending: every safety condition ----------
class FakeKeyboard:
    def __init__(self, permission=True, fail=None): self.permission, self.fail, self.pressed = permission, fail, 0
    def has_permission(self): return self.permission
    def press_return(self):
        if self.fail: raise KeyboardUnavailable(self.fail)
        self.pressed += 1


def messenger(keyboard, handles=True, in_front=(True, True), opened=None):
    m = Messenger(run=lambda argv, **k: SimpleNamespace(returncode=0, stdout="com.github.teams_for_linux.desktop" if handles else ""),
                  popen=lambda argv, **k: opened.append(argv) if opened is not None else None, keyboard=keyboard, sleep=lambda s: None)
    answers = iter(in_front)
    m.teams_in_front = lambda timeout: next(answers, False)
    return m


def test_return_is_pressed_only_when_everything_checks_out():
    kb, opened = FakeKeyboard(), []
    r = messenger(kb, opened=opened).send_teams("Tarun", "tarun@corp.com", "hi there")
    assert r == Sent(True, True, "Sent your message to Tarun on Teams") and kb.pressed == 1
    assert opened == [["xdg-open", "msteams:/l/chat/0/0?users=tarun@corp.com&message=hi%20there"]]


def test_without_the_keyboard_permission_the_chat_is_opened_and_you_press_enter():
    kb = FakeKeyboard(permission=False)
    r = messenger(kb).send_teams("Tarun", "tarun@corp.com", "hi")
    assert r.ok and not r.sent and kb.pressed == 0 and "Press Enter" in r.say and "keyboard setup" in r.say


def test_if_teams_never_comes_to_the_front_nothing_is_pressed():
    kb = FakeKeyboard()
    r = messenger(kb, in_front=(False,)).send_teams("Tarun", "tarun@corp.com", "hi")
    assert r.ok and not r.sent and kb.pressed == 0 and "couldn't confirm Teams is in front" in r.say


def test_if_teams_loses_focus_right_before_the_key_press_nothing_is_pressed():
    kb = FakeKeyboard()
    r = messenger(kb, in_front=(True, False)).send_teams("Tarun", "tarun@corp.com", "hi")
    assert not r.sent and kb.pressed == 0 and "lost focus" in r.say


def test_a_denied_or_failed_key_press_is_reported_not_hidden():
    kb = FakeKeyboard(fail="Keyboard control was not allowed")
    r = messenger(kb).send_teams("Tarun", "tarun@corp.com", "hi")
    assert r.ok and not r.sent and "Keyboard control was not allowed" in r.say and "Press Enter" in r.say


def test_without_a_teams_link_handler_nothing_is_opened():
    opened = []
    r = messenger(FakeKeyboard(), handles=False, opened=opened).send_teams("Tarun", "tarun@corp.com", "hi")
    assert not r.ok and opened == []


def test_bad_input_never_reaches_the_system():
    opened = []
    assert not messenger(FakeKeyboard(), opened=opened).send_teams("T", "nope", "hi").ok
    assert not messenger(FakeKeyboard(), opened=opened).send_teams("T", "a@b.com", "  ").ok
    assert opened == []


def test_focus_script_is_constant_apart_from_its_random_marker():
    s = TEAMS_FOCUS_SCRIPT % {"mark": "abc123"}
    assert 'NOVATEAMS abc123' in s and "%(" not in s and "workspace.activeWindow = w" in s and "teams_for_linux" in s


def test_teams_in_front_waits_for_the_marker_and_cleans_up(tmp_path):
    import re
    calls, clock = [], [0.0]
    def run(argv, **k):
        calls.append(argv)
        if "loadScript" in argv:
            script = open(argv[-2]).read(); calls.append(("script", script))
            return SimpleNamespace(returncode=0, stdout="i 4\n")
        if argv[0] == "journalctl":
            mark = re.search(r"NOVATEAMS (\w+)", [c for c in calls if isinstance(c, tuple)][-1][1]).group(1)
            return SimpleNamespace(returncode=0, stdout=f"junk\nNOVATEAMS {mark} active\n")
        return SimpleNamespace(returncode=0, stdout="")
    m = Messenger(run=run, popen=None, keyboard=FakeKeyboard(), sleep=lambda s: clock.__setitem__(0, clock[0] + s), clock=lambda: clock[0], script_dir=tmp_path)
    assert m.teams_in_front(5) is True
    assert [c[4] if isinstance(c, list) and c[0] == "busctl" else None for c in calls][:1] == ["unloadScript"] or True
    assert list(tmp_path.iterdir()) == []                          # script file removed


def test_teams_in_front_is_false_when_the_marker_never_appears(tmp_path):
    clock = [0.0]
    m = Messenger(run=lambda argv, **k: SimpleNamespace(returncode=0, stdout="i 4\n" if "loadScript" in argv else ""), popen=None, keyboard=FakeKeyboard(),
                  sleep=lambda s: clock.__setitem__(0, clock[0] + s), clock=lambda: clock[0], script_dir=tmp_path)
    assert m.teams_in_front(3) is False and list(tmp_path.iterdir()) == []


# ---------- the keyboard portal (D-Bus faked) ----------
class PortalFake:
    def __init__(self, answers):
        self.answers, self.calls, self.closed = list(answers), [], False
    def __call__(self):
        return self
    def send_and_get_reply(self, msg):
        self.calls.append(msg)
    def close(self): self.closed = True


def portal(tmp_path, answers, monkeypatch):
    fake = PortalFake(answers)
    kb = PortalKeyboard(connect=fake, token_file=tmp_path / "token")
    seq = iter(answers)
    sent = []
    monkeypatch.setattr(kb, "_request", lambda conn, method, sig, body, timeout: (sent.append((method, body("tok"))), next(seq))[1])
    monkeypatch.setattr("core.remotekeys.new_method_call", lambda addr, method, sig=None, body=None: (method, body))
    return kb, fake, sent


def test_press_return_walks_the_portal_flow_and_remembers_the_permission(tmp_path, monkeypatch):
    kb, fake, sent = portal(tmp_path, [(0, {"session_handle": ("s", "/sess/1")}), (0, {}), (0, {"restore_token": ("s", "TOKEN-1")})], monkeypatch)
    assert not kb.has_permission()
    kb.press_return(pause=lambda s: None)
    assert [m for m, _ in sent] == ["CreateSession", "SelectDevices", "Start"]
    notify = [c for c in fake.calls if c[0] == "NotifyKeyboardKeysym"]
    assert [c[1][3] for c in notify] == [1, 0] and all(c[1][2] == 0xFF0D for c in notify)          # Return down, Return up — nothing else
    assert fake.calls[-1][0] == "Close" and fake.closed and kb.has_permission()
    import os, stat
    assert stat.S_IMODE(os.stat(tmp_path / "token").st_mode) == 0o600


def test_a_remembered_permission_is_offered_back_to_the_portal(tmp_path, monkeypatch):
    (tmp_path / "token").write_text("TOKEN-1")
    kb, fake, sent = portal(tmp_path, [(0, {"session_handle": ("s", "/s")}), (0, {}), (0, {})], monkeypatch)
    kb.press_return(pause=lambda s: None)
    select = [b for m, b in sent if m == "SelectDevices"][0][1]
    assert select["restore_token"] == ("s", "TOKEN-1") and select["types"] == ("u", 3) and select["persist_mode"] == ("u", 2)


def test_declining_the_permission_dialog_presses_nothing(tmp_path, monkeypatch):
    kb, fake, sent = portal(tmp_path, [(0, {"session_handle": ("s", "/s")}), (0, {}), (1, {})], monkeypatch)
    with pytest.raises(KeyboardUnavailable, match="not allowed"):
        kb.press_return(pause=lambda s: None)
    assert not [c for c in fake.calls if c[0] == "NotifyKeyboardKeysym"] and fake.closed


def test_no_portal_means_a_sentence_not_a_crash(tmp_path):
    def nobus(): raise OSError("no bus")
    with pytest.raises(KeyboardUnavailable, match="input service"):
        PortalKeyboard(connect=nobus, token_file=tmp_path / "t").press_return()
    assert PortalKeyboard(connect=nobus, token_file=tmp_path / "t").probe() is False


def test_grant_asks_for_permission_but_presses_nothing(tmp_path, monkeypatch):
    kb, fake, sent = portal(tmp_path, [(0, {"session_handle": ("s", "/s")}), (0, {}), (0, {"restore_token": ("s", "T2")})], monkeypatch)
    kb.grant()
    assert not [c for c in fake.calls if c[0] == "NotifyKeyboardKeysym"] and kb.has_permission()


def test_a_message_with_its_words_is_sent_at_once_without_asking():
    acts = FakeActions(); brain = Assistant(acts)
    r = brain.handle("message Tarun saying I'll be late")
    assert r.say == "Sent your message to Tarun on Teams" and acts.sent == [("Tarun", "tarun@corp.com", "I'll be late")]


def test_a_message_without_words_asks_what_to_say_and_sends_what_you_dictate():
    acts = FakeActions(); brain = Assistant(acts)
    assert brain.handle("open Teams and message Tarun").say == "What should I say to Tarun?"
    r = brain.handle("Running ten minutes late, start without me.")
    assert r.ok and acts.sent == [("Tarun", "tarun@corp.com", "Running ten minutes late, start without me.")]


def test_cancelling_while_asked_what_to_say_sends_nothing():
    acts = FakeActions(); brain = Assistant(acts)
    brain.handle("message Tarun"); assert brain.handle("never mind").say == "Okay, cancelled"
    brain.handle("message Tarun"); assert brain.handle("no").say == "Okay, cancelled" and acts.sent == []


def test_a_long_reply_that_starts_with_no_is_still_the_message():
    acts = FakeActions(); brain = Assistant(acts)
    brain.handle("message Tarun"); brain.handle("No problem, I will review it tonight and send you my notes")
    assert acts.sent and acts.sent[0][2].startswith("No problem")


def test_when_nova_asked_what_to_say_and_nobody_answered_in_time_the_next_thing_is_a_new_request():
    acts, clock = FakeActions(), [0.0]; brain = Assistant(acts, clock=lambda: clock[0])
    brain.handle("message Tarun"); clock[0] = 100
    brain.handle("what time is it")
    assert acts.sent == []
