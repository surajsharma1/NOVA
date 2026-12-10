"""The step trace under each answer, the e-mail draft the user can edit before it is sent, and the Assistant settings that choose the brain."""
import json
import time
from types import SimpleNamespace

from assistant.core import Assistant
from assistant.gemma import GemmaBrain
from assistant.llm import Answerer
from assistant.tools import Toolbox
from assistant.trace import Trace
from core.assistant_chat import AssistantChat
from sections_fakes import FakeApi, sections
from test_assistant_sections_mail import data

SENTENCE = "send an email to someone@example.com saying he should study today"


def brain(api=None):
    api = api or FakeApi(data())
    box = Toolbox(SimpleNamespace(), sections=sections(api))
    return api, Assistant(SimpleNamespace(), tools=box)


def wait(chat, job):
    for _ in range(200):
        r = chat.poll(job)
        if r["status"] != "running":
            return r
        time.sleep(0.01)
    raise AssertionError("the request never finished")


# ===================== Trace =====================
def test_a_step_runs_then_finishes_with_its_result_and_duration():
    now = [0.0]
    t = Trace(clock=lambda: now[0])
    step = t.begin("send_email", {"to": "a@b.co", "body": "x" * 900})
    assert t.snapshot()[0]["status"] == "running" and len(t.snapshot()[0]["args"]["body"]) <= 401
    now[0] = 0.25
    t.finish(step, True, "Sent to a@b.co.")
    done = t.snapshot()[0]
    assert done["status"] == "ok" and done["ms"] == 250 and done["text"] == "Sent to a@b.co." and done["label"] == "Send email" and "_t0" not in done
    t.reset()
    assert t.snapshot() == []


def test_a_note_can_wait_for_the_users_yes():
    t = Trace()
    t.note("approval", "Waiting for your yes: send email", "Send an email?", status="waiting", name="send_email")
    assert t.snapshot()[0]["status"] == "waiting"


# ===================== draft, edit, send =====================
def test_the_email_waits_as_a_draft_with_its_trace():
    api, nova = brain()
    asked = nova.handle(SENTENCE)
    assert "yes" in asked.say.lower() and "mail.send" not in api.methods()
    draft = nova.pending_draft()
    assert draft["tool"] == "send_email" and draft["fields"]["to"] == "someone@example.com" and "study" in draft["fields"]["body"]
    assert [s["status"] for s in nova.trace.snapshot()] == ["waiting"]


def test_editing_the_draft_changes_what_the_yes_sends():
    api, nova = brain()
    nova.handle(SENTENCE)
    assert nova.edit_pending({"subject": "Study time", "body": "Please study tonight.", "bogus": "ignored"}).ok
    assert nova.handle("yes").ok
    sent = api.payloads("mail.send")[0]["draft"]
    assert sent == {"to": "someone@example.com", "subject": "Study time", "body": "Please study tonight."}
    steps = nova.trace.snapshot()
    assert steps[0]["name"] == "send_email" and steps[0]["status"] == "ok" and steps[0]["args"]["subject"] == "Study time"


def test_a_bad_address_typed_into_the_draft_is_refused_and_the_old_draft_stays():
    api, nova = brain()
    nova.handle(SENTENCE)
    r = nova.edit_pending({"to": "not an address"})
    assert not r.ok and nova.pending_draft()["fields"]["to"] == "someone@example.com"


def test_saving_as_a_draft_sends_nothing_and_clears_the_request():
    api, nova = brain()
    nova.handle(SENTENCE)
    r = nova.save_pending_draft({"body": "Maybe later."})
    assert r.ok and "mail.send" not in api.methods() and api.payloads("mail.draftSave")[0]["draft"]["body"] == "Maybe later."
    assert nova.pending_draft() is None


def test_discarding_forgets_the_draft():
    api, nova = brain()
    nova.handle(SENTENCE)
    assert nova.handle("no").ok and nova.pending_draft() is None and "mail.send" not in api.methods()


def test_nothing_to_edit_when_nothing_is_waiting():
    _, nova = brain()
    assert not nova.edit_pending({"body": "x"}).ok and nova.pending_draft() is None


# ===================== the page's chat =====================
def test_the_chat_returns_the_steps_and_the_draft_with_the_answer_and_keeps_them_in_history():
    api, nova = brain()
    chat = AssistantChat(nova)
    done = wait(chat, chat.send(SENTENCE))
    assert done["confirm"] and done["draft"]["fields"]["to"] == "someone@example.com" and done["steps"][0]["status"] == "waiting"
    assert chat.history()[-1]["draft"]["tool"] == "send_email"
    assert chat.edit_draft({"body": "Study!"})["draft"]["fields"]["body"] == "Study!"
    sent = wait(chat, chat.send("yes"))
    assert sent["ok"] and sent["draft"] is None and sent["steps"][0]["name"] == "send_email"
    assert api.payloads("mail.send")[0]["draft"]["body"] == "Study!"


def test_the_chat_saves_the_draft_without_sending():
    api, nova = brain()
    chat = AssistantChat(nova)
    wait(chat, chat.send(SENTENCE))
    saved = chat.save_draft({"body": "Later"})
    assert saved["ok"] and saved["draft"] is None and "mail.send" not in api.methods() and chat.history()[-1]["text"].startswith("Saved")


# ===================== the brain settings =====================
def test_the_provider_alone_mode_skips_the_small_model():
    asked = []
    provider = SimpleNamespace(name="Groq", complete=lambda m: asked.append(m) or json.dumps({"say": "hi"}))
    brain_ = GemmaBrain(fallback=provider, enabled=lambda: False)
    assert json.loads(brain_.complete([{"role": "user", "content": "hello"}])) == {"say": "hi"} and asked and brain_.source == "Groq"


def test_turning_the_ai_off_in_settings_stops_the_provider_without_a_restart():
    flag = {"on": False}
    a = Answerer(lambda: {"provider": "groq", "models": {}, "customBase": "", "fallback": True}, SimpleNamespace(get=lambda k: "key"), allowed=lambda: flag["on"])
    try:
        a.complete([{"role": "user", "content": "hi"}])
    except Exception as e:                                    # noqa: BLE001
        assert "turned off" in str(e)
    else:
        raise AssertionError("the AI answered although it was switched off")
    assert not a.available()


# ===================== Assistant settings through the real engine =====================
def test_the_assistant_settings_are_saved_and_checked():
    from core.api import build_dispatcher
    from core.db import Database

    class Keys:
        def __init__(self):
            self.v = {}

        def get(self, k):
            return self.v.get(k, "")

        def set(self, k, v):
            self.v[k] = v

        def delete(self, k):
            self.v.pop(k, None)

        backend = "file"

    api = build_dispatcher(Database(":memory:"), secrets=Keys())
    first = api.call("settings.getAll", {})["data"]
    assert first["assistant_brain"] == "nova" and first["assistant_cloud"] is True and first["listen_always"] is False
    assert api.call("settings.set", {"key": "assistant_brain", "value": "provider"})["data"]["assistant_brain"] == "provider"
    assert api.call("settings.set", {"key": "assistant_cloud", "value": False})["data"]["assistant_cloud"] is False
    assert api.call("settings.set", {"key": "listen_always", "value": True})["data"]["listen_always"] is True
    assert not api.call("settings.set", {"key": "assistant_brain", "value": "bogus"})["ok"]
