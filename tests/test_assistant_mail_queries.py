"""Mail questions in the chat: unread over a period, a sender's name the model garbled, summaries, and no web search for private questions."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from assistant.actions import Result
from assistant.agent import Agent, ground_args
from assistant.core import Assistant
from assistant.gemma import GemmaBrain, wants_summary
from assistant.intents import mail_since, parse
from assistant.office import Office
from assistant.tools import Toolbox
from core.ai import AiError
from sections_fakes import FakeApi, sections
from test_assistant_sections_mail import data

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
QUESTION = "tell me summary of the last email i got from pranay patel"


@pytest.mark.parametrize("phrase,since", [
    ("show me any unread emails i have gotten in last 3 months", "3m"), ("any new emails in the past week", "7d"), ("unread emails from the last year", "1y"),
    ("unread mail in the last 2 weeks", "14d"), ("do i have unread mail in the last day", "1d"), ("check my inbox", ""), ("what are my unread emails", ""),
])
def test_the_period_in_an_unread_question_is_understood(phrase, since):
    i = parse(phrase)
    assert i.name == "unread_mail" and i.args["since"] == since == mail_since(phrase.lower())


class Mail:
    """MailService stand-in that records the Gmail search it was asked for."""

    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def status(self):
        return [{"id": "google", "connected": True}]

    def list(self, name, query="", page=""):
        self.asked.append(query)
        return self.pages


def office(pages):
    mail = Mail(pages)
    return mail, Office(mail, None, now=lambda: NOW)


def row(who, subject, unread=True, date="2026-12-01T10:00:00Z"):
    return {"id": who, "from": f"{who} <{who}@x.com>", "subject": subject, "unread": unread, "date": date}


def test_unread_asks_gmail_for_every_unread_email_in_the_period_not_just_the_newest_page():
    mail, o = office({"messages": [row("sam", "Budget"), row("ann", "Lunch")], "next": ""})
    said = o.unread("3m")
    assert mail.asked == ["is:unread newer_than:3m"] and "2 unread emails in the last 3 months" in said and "sam" in said
    assert o.unread() and mail.asked[-1] == "is:unread"


def test_a_full_page_says_there_are_more_and_an_empty_one_names_the_period():
    _, o = office({"messages": [row("sam", "Budget")], "next": "tok"})
    assert "more than 1 unread emails" in o.unread("7d")
    _, empty = office({"messages": [], "next": ""})
    assert empty.unread("1y") == "You have no unread emails in the last year."


def test_the_chat_passes_the_period_to_the_mail_search():
    mail, o = office({"messages": [row("sam", "Budget")], "next": ""})
    nova = Assistant(SimpleNamespace(unread_mail=lambda since="": Result(True, o.unread(since))))
    assert "last 3 months" in nova.handle("show me any unread emails i have gotten in last 3 months").say and mail.asked == ["is:unread newer_than:3m"]


def test_the_semantic_router_may_leave_the_period_out():
    from assistant.intents import Intent
    from types import MappingProxyType
    mail, o = office({"messages": [], "next": ""})
    nova = Assistant(SimpleNamespace(unread_mail=lambda since="": Result(True, o.unread(since))))
    assert nova._execute(Intent("unread_mail", MappingProxyType({}), "x")).ok and mail.asked == ["is:unread"]


# ---- a name the small model garbled
@pytest.mark.parametrize("args,expected", [
    ({"query": "from:prayunjayt"}, "from:(pranay patel)"),
    ({"query": "from:pranay"}, "from:pranay"),                         # it is in the request: left alone
    ({"query": "budget"}, "budget"),                                   # not a sender search: left alone
])
def test_a_mangled_sender_is_replaced_by_what_the_user_said(args, expected):
    assert ground_args("read_email", args, QUESTION)["query"] == expected


def test_grounding_handles_single_names_and_other_tools():
    assert ground_args("search_mail", {"query": "from:sammm"}, "find emails from sam about lunch") == {"query": "from:sam"}
    assert ground_args("read_email", {"query": "from:xyz"}, "read my latest email") == {"query": "from:xyz"}      # nothing to ground on
    assert ground_args("open_app", {"app": "from:xyz"}, QUESTION) == {"app": "from:xyz"}


def test_the_agent_runs_the_corrected_search_and_the_trace_shows_it():
    api = FakeApi(data())
    box = Toolbox(SimpleNamespace(), sections=sections(api))
    steps = iter([json.dumps({"tool": "read_email", "args": {"query": "from:prayunjayt"}}), json.dumps({"say": "Sam wants Friday."})])
    nova = Assistant(SimpleNamespace(), tools=box, agent=Agent(SimpleNamespace(complete=lambda m: next(steps)), box))
    nova.handle(QUESTION)
    assert api.payloads("mail.search")[0]["query"] == "from:(pranay patel)"
    assert nova.trace.snapshot()[-1]["args"]["query"] == "from:(pranay patel)"


# ---- summaries are written by the provider
def result(name, text="Email from Sam: hello", ok="ok"):
    return {"role": "user", "content": f"TOOL RESULT ({name}, {ok}): {text}"}


def test_a_summary_request_after_reading_goes_to_the_provider():
    base = [{"role": "system", "content": "x"}, {"role": "user", "content": QUESTION}, {"role": "assistant", "content": json.dumps({"tool": "read_email", "args": {}})}]
    assert wants_summary([*base, result("read_email")])
    assert not wants_summary([*base, result("read_email", ok="failed")])
    assert not wants_summary([*base, result("list_windows")])
    assert not wants_summary([{**base[0]}, {"role": "user", "content": "read my latest email"}, base[2], result("read_email")])
    provider = SimpleNamespace(name="Groq", complete=lambda m: json.dumps({"say": "Sam wants to meet on Friday."}))
    brain = GemmaBrain(fallback=provider, generator=object(), tokenizer=object())
    out = brain.complete([*base, result("read_email")])
    assert json.loads(out)["say"].startswith("Sam wants") and brain.source == "Groq"


# ---- private questions never become web searches
def test_a_mail_question_is_not_sent_to_the_web_when_the_ai_is_busy():
    searched = []
    actions = SimpleNamespace(web_search=lambda q: searched.append(q) or Result(True, "Here is what I found"))
    agent = SimpleNamespace(run=lambda q: (_ for _ in ()).throw(AiError("rate", "Rate limit or free quota reached")))
    nova = Assistant(actions, agent=agent, answerer=SimpleNamespace())
    r = nova.handle(QUESTION)
    assert not r.ok and "Rate limit" in r.say and "try again" in r.say.lower() and searched == []


def test_a_general_question_still_falls_back_to_the_web():
    searched = []
    actions = SimpleNamespace(web_search=lambda q: searched.append(q) or Result(True, "Here is what I found"))
    agent = SimpleNamespace(run=lambda q: (_ for _ in ()).throw(AiError("rate", "Rate limit")))
    Assistant(actions, agent=agent, answerer=SimpleNamespace()).handle("who won the world cup in 2018")
    assert searched
