"""The assistant brain: text in -> intent -> (confirmation if risky) -> action -> a sentence to say back."""
import re
import threading
import time
from types import MappingProxyType

from assistant.actions import Actions, Result
from core.ai import AiError
from assistant.intents import Intent, normalize, parse

CONFIRM_TIMEOUT_S = 20
MAX_MESSAGE_CHARS = 500
# The user's own instructions run at once. Only these always wait for a spoken yes: the final consent for anything that powers the computer down.
ALWAYS_CONFIRM = frozenset({"shutdown", "reboot", "suspend", "hibernate", "logout"})
NEEDS_CONFIRMATION = ALWAYS_CONFIRM
_YES = re.compile(r"^(?:yes|yeah|yep|yup|yea|sure|ok|okay|go ahead|do it|confirm|proceed|please do|affirmative|absolutely|of course|alright|right)\b")
_NO = re.compile(r"^(?:no|nope|nah|cancel|stop|don't|do not|never mind|nevermind|abort|negative|wait|hold on)\b")


def is_yes(answer: str) -> bool:
    """"yes", "yeah go ahead", "yes shut it down": an answer that starts with a yes."""
    return bool(_YES.match(answer))


def is_no(answer: str) -> bool:
    return bool(_NO.match(answer))

# Requests whose meaning does not hinge on a hard-to-hear word: a quick transcription is trusted and the slower accurate one is skipped.
CONFIDENT = frozenset({"list_windows", "disk_usage", "top_processes", "biggest_files", "time", "date", "battery", "system_status", "lock", "volume_mute", "volume_unmute", "media_toggle", "media_next",
                       "media_previous", "screenshot", "show_nova", "hide_nova", "ip_address"})

# Quick answers to ONE simple question. A sentence with several parts ("…and is my disk full"), or one asking for judgement ("should I worry"),
# is the agent's job: a rule would answer only half of it.
SIMPLE_QUESTION_RULES = frozenset({"list_webapps", "list_windows", "disk_usage", "biggest_files", "top_processes", "switch_to", "time", "date", "battery", "system_status", "ip_address"})
_COMPOUND = re.compile(r"\b(?:and|also|then|plus|after that)\b|,")
_JUDGEMENT = re.compile(r"\b(?:should i|why|worry|normal|safe|problem|wrong|fix|explain|compare|which one|is that)\b")

ARG_ORDER = {"play_music": ("query", "platform"), "open_top_result": ("query",), "open_tab": ("url",), "send_message": ("name", "email", "body"), "site_search": ("site", "query"), "open_folder": ("folder",), "calculate": ("answer", "spoken"),"open_app": ("app",), "close_app": ("app",), "open_url": ("url",), "web_search": ("query",),
             "volume_set": ("percent",), "volume_change": ("delta",), "wifi": ("on",)}


# Politeness and instructions that only get in the way of a search: "okay can you find out the latest meta policies" -> "the latest meta policies"
_FILLER = re.compile(r"^(?:(?:okay|ok|hey|nova|please|so|well|can you|could you|would you|will you|i want you to|i need you to|i would like you to|"
                     r"find out|find|look up|look for|search for|search|google|tell me|show me|let me know|about)\b\s*)+")


class Assistant:
    def __init__(self, actions: Actions, clock=time.monotonic, answerer=None, agent=None, tools=None):
        """answerer: optional object with ask(text) -> spoken answer (see assistant.llm.Answerer) for anything not understood."""
        self._actions, self._clock, self._answerer = actions, clock, answerer
        self._agent, self._tools = agent, tools      # agent: multi-step AI (assistant.agent); tools: everything it and the rules can do (assistant.tools)
        self._pending = None            # (kind, Intent, deadline)
        self._resume = None             # where the agent stopped when it needed a yes: it finishes answering after the action ran
        self._lock = threading.Lock()   # voice thread and the overlay's text box both call handle()

    def trusts(self, text: str) -> bool:
        """Can this request be acted on from a quick, rough transcription? Numbers, names and open questions cannot: those need the
        accurate model. "Open <exact app or site>" can, because a mishearing would not match an app and would fall through to it."""
        intent = parse(text)
        if intent.name in CONFIDENT:
            return True
        knows = getattr(self._actions, "knows_app", None)
        return intent.name == "open_app" and bool(knows and knows(intent.args["app"]))

    def _confirm_prompt(self, intent: Intent) -> str:
        if intent.name == "lock":
            return "Lock the screen?"
        if self._tools and intent.name in ("run_command", "trash_files", "clean_up", "write_file", "append_file", "replace_in_file"):
            return self._tools.describe(intent.name, dict(intent.args))
        if intent.name == "send_message":
            return f"Send \u201c{intent.args['body']}\u201d to {intent.args['name']} on Teams?"
        return {"shutdown": "Shut down the computer?", "reboot": "Restart the computer?", "suspend": "Put the computer to sleep?", "hibernate": "Hibernate the computer?",
                "logout": "Log out?", "wifi": "Change Wi-Fi?"}.get(intent.name) or f"Close {intent.args.get('app', 'it')}?"

    def expecting(self) -> bool:
        """Is Nova waiting for the user's answer to her own question (yes/no, or the words of a message)? Then any reply is meant for her."""
        return self._pending is not None

    def doubts(self, text: str) -> bool:
        """Would acting on this transcript fail because of what was (probably) misheard? An app that is not installed, a contact that does not
        exist: then a second, more careful transcription is worth its time."""
        intent = parse(text)
        if intent.name == "open_app":
            knows = getattr(self._actions, "knows_app", None)
            return not (knows and knows(intent.args["app"]))
        if intent.name == "message":
            find = getattr(self._actions, "find_contact", None)
            return bool(find) and find(intent.args["who"]) is None
        return False

    def _run(self, intent: Intent, force_confirm: bool = False) -> Result:
        """Confirmation gate, then the action. `force_confirm`: the AI chose this action; a spoken yes comes first."""
        if intent.name == "message":
            return self._start_message(intent)
        if intent.name == "email":
            return self._start_email(intent)
        if force_confirm or intent.name in NEEDS_CONFIRMATION:
            self._pending = ("confirm", intent, self._clock() + CONFIRM_TIMEOUT_S)
            return Result(True, self._confirm_prompt(intent) + " Say yes to confirm")
        return self._execute(intent)

    @staticmethod
    def _spoken_address(who: str) -> str:
        """"john at example dot com" -> john@example.com (as far as it can be undone); anything else is returned unchanged."""
        t = re.sub(r"\s+at\s+", "@", who.strip(), count=1) if " at " in f" {who} " and "@" not in who else who
        return re.sub(r"\s+dot\s+", ".", t).replace(" ", "") if "@" in t else who

    def _start_email(self, intent: Intent) -> Result:
        """"Write an email to Tarun": find the address (contacts file, or spoken), ask what to say, open a filled-in draft for the user to send."""
        from core.webapps import valid_email
        who = self._spoken_address(intent.args["who"])
        if valid_email(who):
            to, label = who, who
        else:
            contact = self._actions.find_contact(who)
            if contact is None:
                return Result(False, f"I don't have {who} in your contacts. Say their e-mail address, or add them to the contacts file")
            to, label = contact.email, contact.name
        provider = intent.args["provider"] or "gmail"
        body = intent.args["body"].strip()[:MAX_MESSAGE_CHARS]
        carried = {"provider": provider, "to": to, "label": label}
        if body:
            return self._compose(carried, body)
        self._pending = ("email_body", Intent("email", MappingProxyType(carried), intent.text), self._clock() + CONFIRM_TIMEOUT_S)
        return Result(True, f"What should the email to {label} say?")

    def _compose(self, carried: dict, body: str) -> Result:
        subject = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0][:70].rstrip(".!?")
        r = self._actions.compose_email(carried["provider"], carried["to"], subject, body)
        return Result(r.ok, r.say)

    def _after_yes(self, intent: Intent, resume) -> Result:
        """The user said yes: do it, then (if an AI request was waiting on it) let the AI finish answering what was originally asked."""
        r = self._execute(intent)
        if resume is None or self._agent is None or resume.get("pending_tool") != intent.name:
            return r
        try:
            outcome = self._agent.resume(resume, r.ok, r.say)
        except AiError:
            return r                                       # the AI is unreachable: the action's own result is still the honest answer
        if outcome.pending:
            name, args = outcome.pending
            self._resume = outcome.state
            return self._run(Intent(name, MappingProxyType(dict(args)), intent.text), force_confirm=True)
        return Result(True, outcome.say or r.say)

    def _start_message(self, intent: Intent) -> Result:
        """"Message Tarun": find them, get the words (ask if they were not said), read them back — sending needs a spoken yes."""
        who = intent.args["who"]
        contact = self._actions.find_contact(who)
        if contact is None:
            return Result(False, f"I don't have {who} in your contacts. Add their name and work e-mail to the contacts file and I can message them")
        body = intent.args["body"].strip()[:MAX_MESSAGE_CHARS]
        carried = MappingProxyType({"name": contact.name, "email": contact.email, "body": body})
        if body:
            return self._run(Intent("send_message", carried, intent.text))
        self._pending = ("body", Intent("send_message", carried, intent.text), self._clock() + CONFIRM_TIMEOUT_S)
        return Result(True, f"What should I say to {contact.name}?")

    def _execute(self, intent: Intent) -> Result:
        if intent.name == "unknown":
            return self._ask(intent.text)
        if self._tools is not None and self._tools.has(intent.name):
            r = self._tools.call(intent.name, dict(intent.args))
            if not r.ok and intent.name == "open_webapp" and self._agent is not None:     # "show me that page in nova": not a web app name: the agent knows what it means
                return self._ask(intent.text)
            return Result(r.ok, r.spoken or r.text)
        method = getattr(self._actions, intent.name)
        return method(*(intent.args[k] for k in ARG_ORDER.get(intent.name, ())))

    def _ask(self, text: str) -> Result:
        """Anything the rules can't act on is a question for the AI; without one, fall back to a web search."""
        question = normalize(text)
        if not question:
            return Result(False, "Sorry, I didn't catch that")
        if self._agent is not None:                      # the AI works out the steps and uses tools; risky ones come back as `pending`
            try:
                outcome = self._agent.run(question)
                if outcome.pending:
                    name, args = outcome.pending
                    self._resume = outcome.state                  # so that after the yes the AI can carry on and answer what was asked
                    return self._run(Intent(name, MappingProxyType(dict(args)), question), force_confirm=True)
                return Result(True, outcome.say)
            except AiError as e:
                reason = "I need an AI key set up for that" if e.kind == "auth" else str(e)
                search = self._actions.web_search(question)
                return Result(search.ok, f"{reason}. {search.say}" if search.ok else reason)
        if self._answerer is not None:
            try:
                reply = self._answerer.ask(question)
                if reply.action:                          # the AI understood a command: it goes through the same safe path
                    return self._run(Intent(reply.action, MappingProxyType(dict(reply.args)), question))
                return Result(True, reply.say)
            except AiError as e:
                reason = "I need an AI key set up for that" if e.kind == "auth" else str(e)
                search = self._actions.web_search(question)
                return Result(search.ok, f"{reason}. {search.say}" if search.ok else reason)
        if len(question.split()) < 2:                        # a stray "yes" / "okay" is not a question worth a browser tab
            return Result(False, "Sorry, I didn't understand that")
        question = _FILLER.sub("", question).strip() or question
        search = self._actions.web_search(question)          # no AI set up (local-only): a question is a web search in Chrome
        return Result(search.ok, search.say if search.ok else "Sorry, I didn't understand that")

    def handle(self, text: str) -> Result:
        """Run one spoken command and return what to say back."""
        with self._lock:
            return self._handle(text)

    def _handle(self, text: str) -> Result:
        if self._pending:
            kind, intent, deadline = self._pending
            resume, self._pending, self._resume = self._resume, None, None
            answer = normalize(text)
            if self._clock() <= deadline:
                if kind == "confirm" and is_yes(answer):
                    return self._after_yes(intent, resume)
                if is_no(answer) and not (kind in ("body", "email_body") and len(answer.split()) > 3):
                    return Result(True, "Okay, cancelled")
                if kind == "email_body" and answer:
                    return self._compose(dict(intent.args), text.strip()[:MAX_MESSAGE_CHARS])
                if kind == "body" and answer:                  # whatever was said now IS the message (the user's own words and punctuation)
                    args = {**intent.args, "body": text.strip()[:MAX_MESSAGE_CHARS]}
                    return self._run(Intent("send_message", MappingProxyType(args), intent.text))
        intent = parse(text)
        if self._agent is not None and intent.name in SIMPLE_QUESTION_RULES and (_COMPOUND.search(normalize(text)) or _JUDGEMENT.search(normalize(text))):
            intent = Intent("unknown", MappingProxyType({}), text)
        return self._run(intent)
