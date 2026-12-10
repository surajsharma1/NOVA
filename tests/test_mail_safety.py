"""SendSafe's rules inside Nova's mail: no replies to bots, never twice, daily limits; and the sentence that used to fail ends up as a real Gmail send."""
import json
from types import SimpleNamespace

import pytest

from assistant.core import Assistant
from assistant.tools import Toolbox
from core.assistant_chat import AssistantChat
from assistant.intents import normalize, parse
from assistant.mail_safety import SendGuard, address_of, skip_reason
from test_assistant_sections_mail import ROWS, data
from sections_fakes import FakeApi, sections

SENTENCE = "ok i want you to do one thing send an message to gmail - someone@example.com saying he should study as he is not working with his studying right now"


# ===================== rules =====================
@pytest.mark.parametrize("sender,own,labels,headers,reason", [
    ("Sam <sam@acme.com>", "me@gmail.com", (), None, ""),
    ("Me <ME@gmail.com>", "me@gmail.com", (), None, "sent_by_self"),
    ("x <x@y.com>", "me@gmail.com", ("SENT",), None, "sent_by_self"),
    ("x <x@y.com>", "", ("SPAM",), None, "spam_or_trash"),
    ("MAILER-DAEMON@y.com", "", (), None, "bounce"),
    ("GitHub <noreply@github.com>", "", (), None, "no_reply_sender"),
    ("Do-Not-Reply <do.not.reply@bank.com>", "", (), None, "no_reply_sender"),
    ("News <hello@news.com>", "", (), {"List-Unsubscribe": "<mailto:x>"}, "mailing_list"),
    ("News <hello@news.com>", "", (), {"Precedence": "bulk"}, "mailing_list"),
    ("Bot <hello@x.com>", "", (), {"Auto-Submitted": "auto-replied"}, "auto_submitted"),
    ("Bot <hello@x.com>", "", (), {"Auto-Submitted": "no"}, ""),
])
def test_skip_reasons(sender, own, labels, headers, reason):
    assert skip_reason(sender, own, labels, headers) == reason


def test_address_of_pulls_the_lowercase_address():
    assert address_of("Sam Rao <Sam.Rao+x@Acme.com>") == "sam.rao+x@acme.com" and address_of("nobody") == ""


def test_the_guard_refuses_a_repeat_then_the_per_recipient_and_daily_limits():
    now = [1000.0]
    g = SendGuard(clock=lambda: now[0], per_recipient=2, per_day=3, window=600)
    assert g.check("a@b.co", "s", "b") == ""
    g.record("a@b.co", "s", "b")
    assert "already sent exactly that" in g.check("A@b.co", "s", "b")
    now[0] += 700
    assert g.check("a@b.co", "s", "b") == ""                      # same text, but long enough ago
    g.record("a@b.co", "s2", "b")
    assert "already sent a@b.co 2 emails" in g.check("a@b.co", "s3", "b")
    g.record("c@d.co", "s", "b")
    assert "today's limit" in g.check("e@f.co", "s", "b")
    now[0] += 86_401
    assert g.check("a@b.co", "s", "b") == ""                      # a new day


# ===================== the Mail section =====================
def test_sending_the_same_mail_twice_is_refused_the_second_time():
    api = FakeApi(data())
    s = sections(api)
    args = {"to": "sam@acme.com", "subject": "Friday", "body": "Friday works."}
    assert s.call("send_email", args).ok
    second = s.call("send_email", args)
    assert not second.ok and "already sent" in second.text and api.methods().count("mail.send") == 1
    assert "already sent" in s.preflight("send_email", args).text


def thread_of(**by_id):
    """mail.thread answering per conversation: {thread id: its last message}."""
    return lambda p: {"id": p["id"], "subject": "x", "messages": [by_id[p["id"]]]}


def test_nova_never_replies_to_a_no_reply_sender():
    api = FakeApi(data(**{"mail.thread": thread_of(t2={"id": "m4", "from": "GitHub <noreply@github.com>", "subject": "PR merged", "body": "merged"})}))
    s = sections(api)
    problem = s.preflight("reply_email", {"body": "thanks", "query": "github"})
    assert problem is not None and "won't reply" in problem.text and "mail.reply" not in api.methods()
    assert not s.call("reply_email", {"body": "thanks", "query": "github"}).ok and "mail.reply" not in api.methods()


def test_nova_never_replies_to_itself():
    rows = [{**ROWS[0], "from": "Sam Rao, Me"}]               # a list row only has display names: the last message tells who really wrote it
    api = FakeApi(data(**{"mail.search": {"threads": rows, "next": "", "estimate": 1},
                          "mail.thread": thread_of(t3={"id": "m6", "from": "Me <me@gmail.com>", "subject": "x", "body": "hi"})}))
    assert "won't reply" in sections(api).preflight("reply_email", {"body": "hi", "query": ""}).text


# ===================== the sentence from the screenshot =====================
def test_an_address_keeps_its_at_sign_when_the_sentence_is_cleaned():
    assert "someone@example.com" in normalize(SENTENCE)


def test_the_sentence_that_used_to_fall_to_a_web_search_is_an_email_to_that_address():
    i = parse(SENTENCE)
    assert i.name == "email" and i.args["who"] == "someone@example.com" and i.args["provider"] == "gmail"
    assert i.args["body"].startswith("he should study as he is not working")


def test_a_message_to_a_person_on_teams_is_still_a_teams_message():
    assert parse("send a message to tarun on teams saying hi").name == "message"


def test_it_sends_through_gmail_after_a_yes_and_never_opens_a_web_app():
    api = FakeApi(data())
    s = sections(api)
    opened = []
    actions = SimpleNamespace(compose_email=lambda *a: opened.append(a), open_webapp=lambda *a: opened.append(a), web_search=lambda q: opened.append(q))
    nova = Assistant.__new__(Assistant)
    nova.__init__(actions, tools=SimpleNamespace(has=lambda n: s.has(n), asks_first=s.asks_first, preflight=s.preflight, describe=s.describe, call=lambda n, a: s.call(n, a)))
    asked = nova.handle(SENTENCE)
    assert "someone@example.com" in asked.say and "yes" in asked.say.lower() and "mail.send" not in api.methods()
    done = nova.handle("yes")
    assert done.ok and "Sent to someone@example.com" in done.say
    sent = api.payloads("mail.send")[0]["draft"]
    assert sent["to"] == "someone@example.com" and "he should study" in sent["body"] and sent["subject"]
    assert opened == []


def test_saying_no_sends_nothing():
    api = FakeApi(data())
    s = sections(api)
    nova = Assistant(SimpleNamespace(), tools=SimpleNamespace(has=s.has, asks_first=s.asks_first, preflight=s.preflight, describe=s.describe, call=s.call))
    nova.handle("send an email to sam@acme.com saying hello there")
    nova.handle("no")
    assert "mail.send" not in api.methods()


# ===================== review fixes =====================
def real(**last):
    return {"id": "m6", "from": "Sam Rao <sam@acme.com>", "subject": "Budget review", "body": "hello", **last}


def test_a_reply_is_judged_on_the_real_sender_not_the_display_name():
    api = FakeApi(data(**{"mail.thread": thread_of(t3=real(**{"from": "GitHub <no-reply@github.com>"}))}))
    assert "won't reply" in sections(api).preflight("reply_email", {"body": "ok", "query": "budget"}).text


def test_a_mailing_list_thread_is_never_replied_to():
    api = FakeApi(data(**{"mail.thread": thread_of(t3=real(unsubscribe={"url": "https://x.co/u", "mailto": ""}))}))
    assert "newsletter" in sections(api).preflight("reply_email", {"body": "ok", "query": "budget"}).text


def test_the_read_back_names_the_address_the_reply_really_goes_to():
    api = FakeApi(data(**{"mail.thread": thread_of(t3=real(**{"from": "Your Bank <bank@bank.com>", "replyTo": "evil@evil.com"}))}))
    s = sections(api)
    args = {"body": "my pin is 1234", "query": "budget"}
    assert "evil@evil.com" in s.describe("reply_email", args)


def test_a_yes_cannot_land_on_a_newer_conversation_than_the_one_read_back():
    rows = [dict(ROWS[0])]
    api = FakeApi(data(**{"mail.search": lambda p: {"threads": list(rows), "next": "", "estimate": 1}, "mail.thread": thread_of(t3=real(), t9=real(id="m9"))}))
    s = sections(api)
    args = {"body": "I'll pay today", "query": ""}
    assert s.preflight("reply_email", args) is None                   # read back about t3
    rows.insert(0, {**ROWS[0], "id": "t9", "ids": ["m9"]})            # a newer email arrives before the yes
    refused = s.call("reply_email", args)
    assert not refused.ok and "newer email" in refused.text and "mail.reply" not in api.methods()
    assert s.preflight("reply_email", args) is None                   # asking again starts fresh, and now means t9
    assert s.call("reply_email", args).ok and api.payloads("mail.reply")[0]["id"] == "m9"


def test_a_trash_is_pinned_the_same_way():
    rows = [dict(ROWS[1])]
    api = FakeApi(data(**{"mail.search": lambda p: {"threads": list(rows), "next": "", "estimate": 1}}))
    s = sections(api)
    assert s.preflight("trash_email", {"query": "github"}) is None
    rows.insert(0, {**ROWS[1], "id": "t8", "ids": ["m8"]})
    assert not s.call("trash_email", {"query": "github"}).ok and "mail.action" not in api.methods()


def test_a_repeated_reply_is_throttled_like_a_send():
    api = FakeApi(data(**{"mail.thread": thread_of(t3=real())}))
    s = sections(api)
    args = {"body": "Friday works.", "query": "budget"}
    assert s.call("reply_email", args).ok
    again = s.call("reply_email", args)
    assert not again.ok and "already sent" in again.text and api.methods().count("mail.reply") == 1


# ---- the confirm gate and the draft card
def waiting():
    api = FakeApi(data())
    s = sections(api)
    nova = Assistant(SimpleNamespace(), tools=Toolbox(SimpleNamespace(), sections=s), clock=lambda: clock[0])
    return api, nova


clock = [100.0]


@pytest.mark.parametrize("answer", ["ok don't send it", "okay cancel that", "sure no wait", "right don't", "yes cancel", "no", "nope"])
def test_a_negated_answer_never_sends(answer):
    clock[0] = 100.0
    api, nova = waiting()
    nova.handle("send an email to sam@acme.com saying hello there")
    assert "cancel" in nova.handle(answer).say.lower() and "mail.send" not in api.methods() and not nova.expecting()


def test_a_plain_yes_still_sends():
    clock[0] = 100.0
    api, nova = waiting()
    nova.handle("send an email to sam@acme.com saying hello there")
    assert nova.handle("yes please").ok and api.methods().count("mail.send") == 1


def test_an_expired_confirm_is_not_offered_and_not_edited():
    clock[0] = 100.0
    api, nova = waiting()
    nova.handle("send an email to sam@acme.com saying hello there")
    assert nova.expecting() and nova.pending_draft() is not None
    clock[0] += 60                                            # longer than a spoken yes waits, shorter than a draft on screen waits
    assert nova.expecting() and nova.pending_draft() is not None
    clock[0] += 200
    assert not nova.expecting() and nova.pending_draft() is None and not nova.edit_pending({"body": "x"}).ok


def test_the_chat_discards_even_an_expired_draft_without_asking_the_ai():
    clock[0] = 100.0
    api, nova = waiting()
    chat = AssistantChat(nova)
    wait_(chat, chat.send("send an email to sam@acme.com saying hello there"))
    clock[0] += 1000
    assert chat.cancel()["ok"] and nova.pending_draft() is None and chat.history()[-1]["text"] == "Okay, cancelled"


def wait_(chat, job):
    import time
    for _ in range(300):
        if chat.poll(job)["status"] != "running":
            return
        time.sleep(0.01)


def test_a_message_to_an_address_on_teams_is_not_an_email():
    assert parse("send a message to john@acme.com on teams").name != "email"
    assert parse("send a message to john@acme.com").name == "email"


# ===================== e-mails the AI provider writes =====================
LONG = ("can you send an email to friend@example.com and stating hi this is an testing mail from nova and send it to him with little bit more details "
        "while saying he is working on an agent creation which is similar to elevenlabs where i need one more thing which is that you need to draft that mail in 200 words")
ESSAY = " ".join(["word"] * 200)


class Writer:
    name = "Groq"

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.asked = reply, error, []

    def complete(self, messages):
        self.asked.append(messages)
        if self.error:
            raise self.error
        return self.reply


def writing(writer):
    api = FakeApi(data())
    nova = Assistant(SimpleNamespace(), answerer=writer, tools=Toolbox(SimpleNamespace(), sections=sections(api)))
    return api, nova


def test_a_long_request_is_written_by_the_ai_and_waits_as_a_draft():
    writer = Writer(json.dumps({"subject": "A test from Nova", "body": ESSAY}))
    api, nova = writing(writer)
    r = nova.handle(LONG)
    assert "yes" in r.say.lower() and "mail.send" not in api.methods()
    draft = nova.pending_draft()
    assert draft["fields"]["to"] == "friend@example.com" and draft["fields"]["subject"] == "A test from Nova" and len(draft["fields"]["body"].split()) == 200
    asked = writer.asked[0][1]["content"]
    assert "200 words" in asked and "elevenlabs" in asked and "friend@example.com" in asked        # the WHOLE request reaches the writer, not its first clause
    assert [s["name"] for s in nova.trace.snapshot()][:1] == ["write_email"] and nova.trace.snapshot()[0]["status"] == "ok"
    assert nova.handle("yes").ok and api.payloads("mail.send")[0]["draft"]["body"] == ESSAY


def test_a_fenced_reply_and_a_missing_subject_are_handled():
    api, nova = writing(Writer("```json\n" + json.dumps({"body": "Hello there. This is the full email."}) + "\n```"))
    nova.handle(LONG)
    assert nova.pending_draft()["fields"]["subject"] == "Hello there"


def test_a_simple_saying_request_keeps_the_users_words_and_never_calls_the_ai():
    writer = Writer(json.dumps({"subject": "x", "body": "y"}))
    api, nova = writing(writer)
    nova.handle("send an email to sam@acme.com saying hello there")
    assert writer.asked == [] and nova.pending_draft()["fields"]["body"] == "hello there"


def test_without_a_working_ai_it_says_so_instead_of_sending_a_short_version():
    from core.ai import AiError
    for error, words in ((AiError("auth", "no key"), "AI provider"), (AiError("off", "off"), "AI provider"), (AiError("rate", "Too many requests"), "couldn't write")):
        api, nova = writing(Writer(error=error))
        r = nova.handle(LONG)
        assert not r.ok and words in r.say and nova.pending_draft() is None and "mail.send" not in api.methods()


def test_garbage_from_the_ai_is_refused():
    api, nova = writing(Writer("sorry, I can't"))
    assert not nova.handle(LONG).ok and nova.pending_draft() is None


def test_a_long_body_passes_validation_but_an_absurd_one_does_not():
    box = Toolbox(SimpleNamespace(), sections=sections(FakeApi(data())))
    assert box.prepare("send_email", {"to": "a@b.co", "subject": "s", "body": "x" * 5000})["body"] == "x" * 5000
    with pytest.raises(ValueError):
        box.prepare("send_email", {"to": "a@b.co", "subject": "s", "body": "x" * 7000})
    with pytest.raises(ValueError):
        box.prepare("run_command", {"command": "x" * 400})
