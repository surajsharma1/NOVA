"""The assistant brain: text in -> intent -> (confirmation if risky) -> action -> a sentence to say back."""
import json
import re
import threading
import time
from types import MappingProxyType

from assistant import log
from assistant.actions import Actions, Result
from core.ai import AiError
from assistant.intents import Intent, normalize, parse
from assistant.trace import Trace
from assistant.reflex import EarlyFire, intent_key, plan_clauses, split_clauses, type_target

CONFIRM_TIMEOUT_S = 20
DRAFT_TIMEOUT_S = 180            # an e-mail draft on screen is edited slowly: it waits longer for its Send than a spoken yes does
MAX_MESSAGE_CHARS = 500
# The user's own instructions run at once. Only these always wait for a spoken yes: the final consent for anything that ends the session or powers
# the computer down. Sleep is not one of them: nothing is lost, and "Nova, sleep" is meant to just do it.
ALWAYS_CONFIRM = frozenset({"shutdown", "reboot", "hibernate", "logout"})
NEEDS_CONFIRMATION = ALWAYS_CONFIRM
_YES = re.compile(r"^(?:yes|yeah|yep|yup|yea|sure|ok|okay|go ahead|do it|confirm|proceed|please do|affirmative|absolutely|of course|alright|right)\b")
_NEGATED = re.compile(r"\b(?:don't|dont|do not|not|no|nope|cancel|never|wait|hold on)\b")      # "ok don't send it" starts with a yes word and is a no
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
# The AI saying it cannot answer (no live data, no such knowledge): the web is shown instead of leaving the user with nothing.
_CANT_ANSWER = re.compile(
    r"\b(?:i (?:do not|don't|can't|cannot|couldn't|could not|am unable to|am not able to|'m unable to|'m not able to) (?:know|find|answer|tell|access|browse|look up|check|provide|see)\b"
    r"|i(?: am|'m) not (?:sure|certain|aware)\b|i have no (?:information|idea|way)|i do not have (?:access|information|real-?time|live|any)|i don't have (?:access|information|real-?time|live|any)"
    r"|(?:no|without) (?:real-?time|live|current) (?:data|information|access)|beyond my knowledge|as an ai)", re.I)
_COMPOUND = re.compile(r"\b(?:and|also|then|plus|after that)\b|,")
_JUDGEMENT = re.compile(r"\b(?:should i|why|worry|normal|safe|problem|wrong|fix|explain|compare|which one|is that)\b")

ARG_ORDER = {"play_music": ("query", "platform"), "open_top_result": ("query",), "open_tab": ("url",), "send_message": ("name", "email", "body"), "site_search": ("site", "query"), "open_folder": ("folder",), "screenshot": ("mode",), "open_screenshot": ("which",), "calculate": ("answer", "spoken"),"open_app": ("app",), "close_app": ("app",), "open_url": ("url",), "web_search": ("query",),
             "volume_set": ("percent",), "agenda": ("day",), "add_task": ("title",), "remember": ("text",), "recall": ("query",), "remind": ("text",), "where_is": ("target",), "volume_change": ("delta",), "wifi": ("on",), "unread_mail": ("since",)}
ARG_DEFAULTS = {"since": ""}                 # arguments a rule may leave out (the meaning-based router knows no time period)


def _arg(intent, key):
    return intent.args.get(key, ARG_DEFAULTS[key]) if key in ARG_DEFAULTS else intent.args[key]


# Politeness and instructions that only get in the way of a search: "okay can you find out the latest meta policies" -> "the latest meta policies"
_FILLER = re.compile(r"^(?:(?:okay|ok|hey|nova|please|so|well|can you|could you|would you|will you|i want you to|i need you to|i would like you to|"
                     r"find out|find|look up|look for|search for|search|google|tell me|show me|let me know|about)\b\s*)+")


_PRIVATE = re.compile(r"\b(?:e-?mails?|mails?|inbox|gmail|notes?|calendar|meetings?|tasks?|workflows?|docker|projects?)\b", re.I)
_ADDRESS_IN = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_MAIL_WORD = re.compile(r"\b(?:e-?mails?|mails?|messages?|gmail)\b", re.I)
_SEND_WORD = re.compile(r"\b(?:send|write|draft|compose|e-?mail|mail)\b", re.I)
# Instructions about HOW to write it: the rules would keep only a few words of such a request, so the AI provider writes it and the user reviews it.
_DRAFT_CUES = re.compile(r"\b(?:\d+\s*words?|detail(?:s|ed)?|elaborate|professional|formal|polite|friendly|paragraphs?|explain|mention|include|describe|more)\b", re.I)
LONG_REQUEST_WORDS = 22
MAX_DRAFT_CHARS = 6000
DRAFT_SYSTEM = ("You write e-mails for the user, who is sending it from their own Gmail. Follow their instructions exactly: who it is for, what to say, how long (if they say "
                "a number of words, match it closely) and the tone. Use only the facts they give; never invent names, numbers or promises. Write in the first person as the "
                "user, greet the recipient naturally, end with a short sign-off and no made-up name. Reply with ONE JSON object and nothing else: "
                '{"subject": "<short subject>", "body": "<the full e-mail text, with \\n for line breaks>"}.')


def _parse_draft(text: str):
    """(subject, body) from the model's reply (JSON, possibly fenced); None when there is no usable body."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    m = re.search(r"\{.*\}", body, re.S)
    try:
        obj = json.loads(m.group()) if m else {}
    except ValueError:
        obj = {}
    mail = str(obj.get("body", "")).strip() if isinstance(obj, dict) else ""
    if not mail:
        return None
    subject = str(obj.get("subject", "")).strip().replace("\n", " ")[:120] or re.split(r"(?<=[.!?])\s", mail, maxsplit=1)[0][:70].rstrip(".!?")
    return subject, mail[:MAX_DRAFT_CHARS]


class Assistant:
    def __init__(self, actions: Actions, clock=time.monotonic, answerer=None, agent=None, tools=None, semantic=None):
        """answerer: optional object with ask(text) -> spoken answer (see assistant.llm.Answerer) for anything not understood."""
        self._actions, self._clock, self._answerer = actions, clock, answerer
        self._agent, self._tools = agent, tools      # agent: multi-step AI (assistant.agent); tools: everything it and the rules can do (assistant.tools)
        self._pending = None            # (kind, Intent, deadline)
        self._resume = None             # where the agent stopped when it needed a yes: it finishes answering after the action ran
        self._early = EarlyFire(clock)
        self._semantic = semantic        # assistant.semantic.SemanticRouter: understands a rephrased request by meaning (None: rules only)
        self._lock = threading.RLock()  # voice thread and the overlay's text box both call handle()
        self.trace = Trace()            # the steps of the request being handled (the Assistant page shows them under the answer)
        if tools is not None:
            tools.observer = self.trace
        if agent is not None:
            agent.trace = self.trace

    def trusts(self, text: str) -> bool:
        """Can this request be acted on from a quick, rough transcription? Numbers, names and open questions cannot: those need the
        accurate model. "Open <exact app or site>" can, because a mishearing would not match an app and would fall through to it."""
        intent = parse(text)
        if intent.name in CONFIDENT:
            return True
        knows = getattr(self._actions, "knows_app", None)
        return intent.name == "open_app" and bool(knows and knows(intent.args["app"]))

    def _asks_first(self, intent: Intent) -> bool:
        asks = getattr(self._tools, "asks_first", None)             # a stand-in toolbox without sections has none
        return asks is not None and self._tools.has(intent.name) and asks(intent.name, dict(intent.args))

    def _confirm_prompt(self, intent: Intent) -> str:
        if intent.name == "lock":
            return "Lock the screen?"
        if self._tools and (intent.name in ("run_command", "trash_files", "clean_up", "write_file", "append_file", "replace_in_file") or self._asks_first(intent)):
            return self._tools.describe(intent.name, dict(intent.args))
        if intent.name == "send_message":
            return f"Send \u201c{intent.args['body']}\u201d to {intent.args['name']} on Teams?"
        return {"shutdown": "Shut down the computer?", "reboot": "Restart the computer?", "suspend": "Put the computer to sleep?", "hibernate": "Hibernate the computer?",
                "logout": "Log out?", "wifi": "Change Wi-Fi?"}.get(intent.name) or f"Close {intent.args.get('app', 'it')}?"

    def due_reminders(self) -> list:
        """What was asked to be reminded of and is due now (each returned once)."""
        fn = getattr(self._actions, "due_reminders", None)
        return fn() if fn else []

    def expecting(self) -> bool:
        """Is Nova waiting for the user's answer to her own question (yes/no, or the words of a message)? Then any reply is meant for her."""
        return self._pending is not None and self._clock() <= self._pending[2]            # after its deadline a yes means nothing: the page must not offer it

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
        if self._asks_first(intent):                        # NOVA's own deletes, stops, restarts, workflow runs: read back first, even for the user's own words
            problem = self._tools.preflight(intent.name, dict(intent.args))
            if problem is not None:                          # locked, not found, "which one?": that is the answer, no yes needed
                return Result(problem.ok, problem.spoken or problem.text)
            force_confirm = True
        if force_confirm or intent.name in NEEDS_CONFIRMATION:
            self._pending = ("confirm", intent, self._clock() + (DRAFT_TIMEOUT_S if intent.name in self.EDITABLE else CONFIRM_TIMEOUT_S))
            self.trace.note("approval", f"Waiting for your yes: {intent.name.replace('_', ' ')}", self._confirm_prompt(intent), status="waiting", name=intent.name)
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
        if carried["provider"] == "gmail" and self._tools is not None and self._tools.has("send_email"):
            # Gmail is connected inside NOVA: send it for real (read back, then a spoken yes) instead of opening the Gmail web app
            return self._run(Intent("send_email", MappingProxyType({"to": carried["to"], "subject": subject[:1].upper() + subject[1:], "body": body}), subject))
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
            if not r.ok and intent.name in ("open_webapp", "open_app") and self._agent is not None:     # "show me that page in nova": not a web app name: the agent knows what it means
                return self._ask(intent.text)
            return Result(r.ok, r.spoken or r.text)
        method = getattr(self._actions, intent.name)
        step = self.trace.begin(intent.name, {k: _arg(intent, k) for k in ARG_ORDER.get(intent.name, ()) if k in intent.args})
        result = method(*(_arg(intent, k) for k in ARG_ORDER.get(intent.name, ())))
        self.trace.finish(step, result.ok, result.say)
        return result

    def _ask(self, text: str) -> Result:
        """Anything the rules can't act on is a question for the AI; without one, fall back to a web search."""
        question = normalize(text)
        if not question:
            return Result(False, "Sorry, I didn't catch that")
        meant = self._semantic.route(question) if self._semantic is not None else None
        if meant is not None:                                  # "am I free this afternoon": no rule, but the meaning is clear
            return self._execute(meant)
        if self._agent is not None:                      # the AI works out the steps and uses tools; risky ones come back as `pending`
            try:
                outcome = self._agent.run(question)
                if outcome.pending:
                    name, args = outcome.pending
                    self._resume = outcome.state                  # so that after the yes the AI can carry on and answer what was asked
                    return self._run(Intent(name, MappingProxyType(dict(args)), question), force_confirm=True)
                return self._or_the_web(question, outcome.say)
            except AiError as e:
                return self._ai_unavailable(question, e)
        if self._answerer is not None:
            try:
                reply = self._answerer.ask(question)
                if reply.action:                          # the AI understood a command: it goes through the same safe path
                    return self._run(Intent(reply.action, MappingProxyType(dict(reply.args)), question))
                return self._or_the_web(question, reply.say)
            except AiError as e:
                return self._ai_unavailable(question, e)
        if len(question.split()) < 2:                        # a stray "yes" / "okay" is not a question worth a browser tab
            return Result(False, "Sorry, I didn't understand that")
        question = _FILLER.sub("", question).strip() or question
        search = self._actions.web_search(question)          # no AI set up (local-only): a question is a web search in Chrome
        return Result(search.ok, search.say if search.ok else "Sorry, I didn't understand that")

    def _or_the_web(self, question: str, said: str) -> Result:
        """The AI's answer, unless it says it cannot answer: then the web results for the question open in the conversation window."""
        if not _CANT_ANSWER.search(said or ""):
            return Result(True, said)
        search = self._actions.web_search(_FILLER.sub("", question).strip() or question)
        log.get().info("the AI could not answer %r: showing the web", question)
        return Result(True, f"{said.rstrip('. ')}. {search.say}" if search.ok else said)

    def _ai_unavailable(self, question: str, error: AiError) -> Result:
        """The AI could not answer: say why in plain words (never a status code), and search the web for the question instead."""
        if error.kind == "auth":
            reason = "I need an AI key set up for that"
        elif error.kind == "server":                       # "The provider had a problem (500)." is for the log, not for speaking
            reason = "The AI isn't answering right now"
        else:
            reason = str(error).strip().rstrip(".") or "The AI isn't answering right now"
        log.get().info("AI unavailable (%s): %s", error.kind, error)
        if _PRIVATE.search(question):                       # a question about the user's own mail, notes or calendar is never a web search
            return Result(False, f"{reason}. Please try again in a moment")
        search = self._actions.web_search(question)
        return Result(search.ok, f"{reason}. {search.say}" if search.ok else reason)

    def handle(self, text: str) -> Result:
        """Run one spoken command and return what to say back."""
        with self._lock:
            self.trace.reset()
            return self._handle(text)

    # ---- e-mails the AI provider writes from the user's instructions ("…with more details, about 200 words")
    def _wants_ai_draft(self, text: str):
        """The recipient's address when this is an e-mail request that needs real writing (long, or with instructions on length, detail or tone); else None."""
        if getattr(self._answerer, "complete", None) is None or self._tools is None or not self._tools.has("send_email"):
            return None
        found = _ADDRESS_IN.search(text)
        if not found or not _MAIL_WORD.search(text) or not _SEND_WORD.search(text) or re.search(r"\bon\s+(?:teams|slack)\b", text, re.I):
            return None
        return found.group().lower() if len(text.split()) > LONG_REQUEST_WORDS or _DRAFT_CUES.search(text) else None

    def _draft_with_ai(self, text: str, to: str) -> Result:
        messages = [{"role": "system", "content": DRAFT_SYSTEM}, {"role": "user", "content": f"Recipient: {to}\nWhat the user asked for: {text.strip()[:2000]}"}]
        who = getattr(self._answerer, "name", "AI provider")
        step = self.trace.begin("write_email", {"to": to, "asked": text.strip()})
        try:
            drafted = _parse_draft(self._answerer.complete(messages))
        except AiError as e:
            self.trace.finish(step, False, str(e))
            reason = "I need an AI provider to write that email. Set one up in Assistant settings" if e.kind in ("auth", "off") else f"{str(e).strip().rstrip('.')}. I couldn't write the email just now"
            return Result(False, reason)
        if drafted is None:
            self.trace.finish(step, False, "The AI did not return an email")
            return Result(False, "The AI didn't give me an email to show you. Try asking again")
        subject, body = drafted
        self.trace.finish(step, True, f"{who} wrote {len(body.split())} words")
        return self._run(Intent("send_email", MappingProxyType({"to": to, "subject": subject, "body": body}), text))

    # ---- an e-mail waiting for the user's yes, shown as a draft they can edit
    EDITABLE = {"send_email": ("to", "subject", "body"), "reply_email": ("body",)}

    def pending_draft(self):
        """None, or {"tool", "question", "fields"} when the thing waiting for a yes is an e-mail the user can still change."""
        with self._lock:
            pending = self._pending
            if not pending or pending[0] != "confirm" or pending[1].name not in self.EDITABLE or self._tools is None or self._clock() > pending[2]:
                return None
            intent = pending[1]
            args = dict(intent.args)
            return {"tool": intent.name, "question": self._tools.describe(intent.name, args), "fields": {k: str(args.get(k, "")) for k in self.EDITABLE[intent.name]}}

    def edit_pending(self, fields: dict) -> Result:
        """The user changed the draft on screen: the yes that follows sends THIS text. Checked like any call (address, limits)."""
        with self._lock:
            if self.pending_draft() is None:
                return Result(False, "That draft has expired. Ask me again")
            _, intent, _ = self._pending
            allowed = self.EDITABLE[intent.name]
            changes = {k: str(v) for k, v in dict(fields or {}).items() if k in allowed}
            try:
                args = self._tools.prepare(intent.name, {**dict(intent.args), **changes})
            except ValueError as e:
                return Result(False, str(e))
            problem = self._tools.preflight(intent.name, args)
            if problem is not None and not problem.ok:
                return Result(False, problem.spoken or problem.text)
            self._pending = ("confirm", Intent(intent.name, MappingProxyType(args), intent.text), self._clock() + DRAFT_TIMEOUT_S)
            return Result(True, "Draft updated")

    def save_pending_draft(self, fields: dict) -> Result:
        """Keep the new e-mail that was waiting for a yes as a draft in Gmail (nothing is sent), then forget the request."""
        with self._lock:
            edited = self.edit_pending(fields)
            if not edited.ok:
                return edited
            intent = self._pending[1]
            if intent.name != "send_email" or not self._tools.has("draft_email"):
                return Result(False, "Only a new e-mail can be saved as a draft")
            self.trace.reset()
            saved = self._tools.call("draft_email", {k: intent.args[k] for k in ("to", "subject", "body")})
            if saved.ok:
                self._pending = self._resume = None
            return Result(saved.ok, saved.text)

    def cancel_pending(self) -> None:
        with self._lock:
            self._pending = self._resume = None

    def early(self, text: str) -> None:
        """A partial transcript of a sentence still being spoken. Launches an app the moment its clause is certain; the final pass will not repeat it."""
        if self._pending or not self._lock.acquire(blocking=False):
            return
        try:
            knows = getattr(self._actions, "knows_app", None)
            for intent in self._early.feed(text, known=lambda i: bool(knows and knows(i.args["app"]))):
                self._early.says.append(self._execute(intent).say)
        finally:
            self._lock.release()

    @staticmethod
    def _dictation(intent: Intent, text: str) -> Intent:
        """"type in notepad. I just built an app": the app is where to type, never part of the text."""
        target = type_target(text) if intent.name == "type_text" else None
        if target is None:
            return intent
        payload, place = target
        return Intent("type_text", MappingProxyType({**intent.args, "text": payload, "app": place or intent.args.get("app", "")}), intent.text)

    def _finish_early(self, text: str) -> Result:
        """The sentence ended after some of it already ran: do only what is left, and report everything once."""
        said = list(self._early.says)
        intents = [parse(c) for c in split_clauses(text)] or [parse(text)]
        rest = self._early.remaining(intents)
        self._early.reset()
        results = [self._run(self._dictation(i, i.text)) for i in rest]
        all_say = [*said, *(r.say for r in results if r.say)]
        return Result(all(r.ok for r in results), ". ".join(s.rstrip(".") for s in all_say))

    def early_cancel(self) -> None:
        """The sentence an early start belonged to was dropped (not for Nova): forget it, so the next command is not mixed up with it."""
        self._early.reset()

    def _run_many(self, intents: list) -> Result:
        results = [self._execute(i) for i in intents]      # a failing clause is reported but never stops the ones after it
        return Result(all(r.ok for r in results), ". ".join(r.say.rstrip(".") for r in results if r.say))

    def _handle(self, text: str) -> Result:
        if self._pending:
            kind, intent, deadline = self._pending
            resume, self._pending, self._resume = self._resume, None, None
            answer = normalize(text)
            if self._clock() <= deadline:
                if kind == "confirm" and (is_no(answer) or _NEGATED.search(answer)):
                    return Result(True, "Okay, cancelled")
                if kind == "confirm" and is_yes(answer):
                    return self._after_yes(intent, resume)
                if is_no(answer) and not (kind in ("body", "email_body") and len(answer.split()) > 3):
                    return Result(True, "Okay, cancelled")
                if kind == "email_body" and answer:
                    return self._compose(dict(intent.args), text.strip()[:MAX_MESSAGE_CHARS])
                if kind == "body" and answer:                  # whatever was said now IS the message (the user's own words and punctuation)
                    args = {**intent.args, "body": text.strip()[:MAX_MESSAGE_CHARS]}
                    return self._run(Intent("send_message", MappingProxyType(args), intent.text))
        if self._early.fired:
            return self._finish_early(text)
        self._early.reset()
        to = self._wants_ai_draft(text)
        if to:                                             # "email X … with more details, 200 words": the AI writes it, the user reviews and sends it
            return self._draft_with_ai(text, to)
        planned = plan_clauses(text)
        if planned:                                        # "open Firefox and turn the volume down": each simple clause runs, in order
            return self._run_many(planned)
        intent = self._dictation(parse(text), text)
        if self._agent is not None and intent.name in SIMPLE_QUESTION_RULES and (_COMPOUND.search(normalize(text)) or _JUDGEMENT.search(normalize(text))):
            intent = Intent("unknown", MappingProxyType({}), text)
        return self._run(intent)
