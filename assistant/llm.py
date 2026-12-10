"""Answers for anything the rule-based parser can't act on ("what is the capital of France", "explain DNS"), using the AI
provider(s) already set up in NOVA (Assistant → Setup). Replies are shaped for being spoken: short, plain text."""
import json
import os
import re
import time
from dataclasses import dataclass

import urllib.error
import urllib.request
from urllib.parse import urlparse

from assistant import log
from core.ai import UA, AiError, AiService, ModelResolver, PROVIDERS, _http_error, provider_base, provider_model, validate_config

# Actions the AI may ask for. Power actions (shutdown, restart, logout) and closing apps are NOT here: those only run when the user
# says them outright, and always with a spoken confirmation.
ROUTABLE = {
    "open_app": {"app": str}, "open_url": {"url": str}, "web_search": {"query": str}, "site_search": {"site": str, "query": str},
    "open_folder": {"folder": str}, "volume_set": {"percent": int}, "volume_change": {"delta": int}, "volume_mute": {},
    "volume_unmute": {}, "media_toggle": {}, "media_next": {}, "media_previous": {}, "lock": {}, "screenshot": {"mode": str}, "open_screenshot": {"which": str}, "time": {},
    "date": {}, "battery": {}, "system_status": {}, "ip_address": {}, "show_nova": {}, "hide_nova": {},
}
_CATALOGUE = "; ".join(f"{name}({', '.join(args)})" if args else name for name, args in ROUTABLE.items())
SYSTEM = ("You are Nova, a voice assistant running on the user's Linux (KDE) laptop. The user spoke to you; the text may contain small "
          "speech-recognition mistakes, so infer what they meant.\n"
          "1. If they want the computer to DO something that one of these actions covers, reply with ONLY a JSON object like "
          '{"action": "open_app", "args": {"app": "firefox"}} and nothing else. Actions: ' + _CATALOGUE + ". "
          "volume_set takes percent 0-100; volume_change takes delta -50..50; open_url takes a full web address.\n"
          "2. Otherwise answer their question or chat in one to three short, plain sentences that will be read aloud. For a how-to question "
          "give the few steps, one per line. Write keyboard shortcuts plainly as Ctrl+W or Alt+F4: never in brackets, braces or quotes. "
          "No markdown, links or emojis. If it needs live data you do not have (weather, news, prices, scores), say so in a few words.")
MAX_ARG_CHARS = 200
MAX_SPOKEN_CHARS = 2500        # a safety net only: what is shown is what is spoken, all of it
DEADLINE_S = 30
MAX_HISTORY = 6
_TRAILING_JSON = re.compile(r'\{(?:[^{}]|\{[^{}]*\})*\}\s*$', re.S)


_NAMED = r"(?:Ctrl|Control|Alt|Shift|Super|Meta|Cmd|Command|Win|Tab|Esc|Escape|Enter|Return|Space|Delete|Del|Backspace|F\d{1,2})"
_KEY = rf"(?:{_NAMED}|[A-Z0-9])"
_COMBO = re.compile(rf"[\[{{<]?{_KEY}[\]}}>]?(?:[ \t]*\+[ \t]*[\[{{<]?{_KEY}[\]}}>]?)+(?![\w+])")
_LONE_KEY = re.compile(rf"[\[{{<]\s*({_NAMED})\s*[\]}}>]")
_NAMED_RE = re.compile(rf"{_NAMED}$")


def key_combos(text: str, fn) -> str:
    """Apply `fn(keys)` to every keyboard shortcut ("Ctrl+W", "{Ctrl} + {W}", "[Alt+F4]"). A plain sum like "5 + 3" is not one: it needs a named key."""
    def hit(m):
        keys = [k for k in re.split(r"[ \t]*\+[ \t]*", re.sub(r"[\[\]{}<>]", "", m.group(0)))]
        return fn(keys) if any(_NAMED_RE.match(k) for k in keys) else m.group(0)
    return _COMBO.sub(hit, text)


def tidy_shortcuts(text: str) -> str:
    """"{Ctrl} + {W}", "[Alt+F4]", "<Ctrl>+<Shift>+T" -> "Ctrl+W", "Alt+F4", "Ctrl+Shift+T": the brackets are formatting noise, not part of the key."""
    return _LONE_KEY.sub(r"\1", key_combos(text, "+".join))


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = tidy_shortcuts(text)
    text = re.sub(r"[*_`#>]+", "", text)
    text = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())      # lines are kept: steps stay steps on screen
    text = re.sub(r"\n{2,}", "\n", text).strip()
    if len(text) <= MAX_SPOKEN_CHARS:
        return text
    cut = text[:MAX_SPOKEN_CHARS]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"


@dataclass(frozen=True)
class Reply:
    """What the AI decided: words to say, or an allowed action to run (never both)."""
    say: str = ""
    action: str = ""
    args: tuple = ()          # ((name, value), ...) — immutable on purpose


def _coerce(kind, value):
    if kind is int:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError
        return int(float(value))
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_ARG_CHARS:
        raise ValueError
    return value.strip()


def parse_reply(text: str) -> Reply:
    """JSON action -> Reply(action=...) after validating the name and every argument; anything else is spoken text."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    if body.startswith("{"):
        try:
            obj = json.loads(body)
            name, args = obj["action"], obj.get("args") or {}
            spec = ROUTABLE[name]
            if set(args) != set(spec):
                raise ValueError
            return Reply(action=name, args=tuple((k, _coerce(kind, args[k])) for k, kind in spec.items()))
        except (ValueError, KeyError, TypeError):
            return Reply(say="Sorry, I couldn't work out how to do that")
    return Reply(say=clean_for_speech(text))


def trailing_json(text: str) -> str:
    """The OUTERMOST JSON object that runs to the end of `text` (the model's answer, written after its thinking), or "". Trying every "{" from the
    left means {"tool": …, "args": {…}} is found whole, never just its inner {…}."""
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            obj, end = decoder.raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and not text[m.start() + end:].strip():
            return text[m.start():].strip()
    return ""


def stream_reply(base: str, key: str, model: str, messages: list, opener=urllib.request.urlopen, timeout: int = 60):
    """Text pieces of the model's reply (POST {base}/chat/completions, SSE). Like core.ai.chat_stream, with one addition: some reasoning models
    (gpt-oss on Groq) write their whole answer — including a {"tool": …} / {"say": …} JSON — into a separate `reasoning` field and leave the
    visible `content` empty. When that happens the JSON found at the end of the reasoning is used instead of nothing."""
    req = urllib.request.Request(
        f"{base}/chat/completions", method="POST",
        data=json.dumps({"model": model, "messages": messages, "stream": True, "temperature": 0.4, "max_tokens": 900}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}", "X-Title": "NOVA", "User-Agent": UA})
    try:
        resp = opener(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise _http_error(e.code, e.read(2000).decode(errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError):
        raise AiError("network", f"Could not reach {urlparse(base).hostname}. Check your connection.")
    reasoning, got_content = [], False
    with resp:
        for raw in resp:
            line = raw.decode(errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            if "error" in obj:
                code = obj["error"].get("code", 500)
                raise _http_error(int(code) if str(code).isdigit() else 500, json.dumps(obj))
            for choice in obj.get("choices", []):
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    got_content = True
                    yield delta["content"]
                piece = delta.get("reasoning") or delta.get("reasoning_content")
                if piece:
                    reasoning.append(piece)
    if not got_content and reasoning:
        found = trailing_json("".join(reasoning))
        if found:
            yield found


RETRY_KINDS, RETRY_PAUSE_S = ("server", "network"), 0.8       # a provider hiccup (HTTP 500, a dropped connection) deserves one more try before giving up


class Answerer:
    def __init__(self, get_config, secrets, resolver=None, stream=stream_reply, clock=time.monotonic, sleep=time.sleep, allowed=lambda: True):
        self._allowed = allowed                                   # Assistant settings: "Use my AI provider" can be switched off without restarting
        self._cfg, self._secrets, self._resolver, self._stream, self._clock, self._sleep = get_config, secrets, resolver, stream, clock, sleep
        self._order = AiService(get_config, secrets).order        # reuse NOVA's provider ordering/fallback rules
        self._history: list = []

    @classmethod
    def from_settings(cls, settings, secrets):
        if explicitly_local_only():
            return None
        def config():
            raw = settings.get("ai_config")
            try:
                return validate_config(json.loads(raw)) if raw else validate_config({})
            except (ValueError, AiError):
                return validate_config({})
        return cls(config, secrets, ModelResolver(settings, secrets), allowed=lambda: settings.get("assistant_local_only") != "1")

    @property
    def name(self) -> str:
        """The provider that will answer first, by its display name ("Groq"), for the step trace."""
        order = self._order(self._cfg())
        return PROVIDERS.get(order[0], {}).get("name", "AI provider") if order else "AI provider"

    def _providers(self, cfg) -> list:
        if not self._allowed():
            raise AiError("off", "The AI is turned off in the Assistant settings")
        return self._order(cfg)

    def available(self) -> bool:
        return self._allowed() and bool(self._order(self._cfg()))

    def ask(self, question: str) -> Reply:
        """Decide what to do with `question`. Raises AiError (message is safe to say) when no provider can answer."""
        cfg = self._cfg()
        providers = self._providers(cfg)
        if not providers:
            raise AiError("auth", "I need an AI key for that")
        messages = [{"role": "system", "content": f"{SYSTEM}\nToday is {time.strftime('%A %-d %B %Y')}."}, *self._history[-MAX_HISTORY:], {"role": "user", "content": question}]
        deadline, last = self._clock() + DEADLINE_S, None
        for pid in providers:
            try:
                text = self._ask_retrying(pid, cfg, messages, deadline)
            except AiError as e:
                last = e
                if e.kind not in ("rate", "server", "network", "model"):
                    break
                continue
            reply = parse_reply(text)
            if reply.say or reply.action:
                remembered = reply.say or f"(did: {reply.action})"
                self._history = (self._history + [{"role": "user", "content": question}, {"role": "assistant", "content": remembered}])[-MAX_HISTORY:]
                return reply
        raise last or AiError("bad", "I didn't get an answer")

    def complete(self, messages: list) -> str:
        """The raw reply to a full conversation (used by the agent, which keeps its own history). Raises AiError."""
        cfg = self._cfg()
        providers = self._providers(cfg)
        if not providers:
            raise AiError("auth", "I need an AI key for that")
        deadline, last = self._clock() + DEADLINE_S, None
        for pid in providers:
            try:
                text = self._ask_retrying(pid, cfg, messages, deadline)
            except AiError as e:
                last = e
                if e.kind not in ("rate", "server", "network", "model"):
                    break
                continue
            if text.strip():
                return text
        raise last or AiError("bad", "I didn't get an answer")

    def _ask_retrying(self, pid, cfg, messages, deadline) -> str:
        """`_ask_one`, with a single retry after a transient server or network error (never after a wrong key or an unknown model)."""
        try:
            return self._ask_one(pid, cfg, messages, deadline)
        except AiError as e:
            if e.kind not in RETRY_KINDS or self._clock() + RETRY_PAUSE_S >= deadline:
                raise
            log.get().info("AI provider %s failed (%s): trying once more", pid, e.kind)
            self._sleep(RETRY_PAUSE_S)
            return self._ask_one(pid, cfg, messages, deadline)

    def _ask_one(self, pid, cfg, messages, deadline) -> str:
        base, key = provider_base(pid, cfg), self._secrets.get(f"key:{pid}")
        model = self._resolver.model_for(pid, cfg) if self._resolver else provider_model(pid, cfg)
        out = []
        for piece in self._stream(base, key, model, messages):
            out.append(piece)
            if self._clock() > deadline:
                raise AiError("network", "The AI took too long")
        return "".join(out)


def local_only(env=os.environ) -> bool:
    """Nova answers nothing through a cloud AI unless NOVA_LOCAL_ONLY=0: open questions become a web search in Chrome instead."""
    return env.get("NOVA_LOCAL_ONLY", "1").strip() != "0"


def explicitly_local_only(env=os.environ) -> bool:
    """The launcher scripts or the user's shell said NOVA_LOCAL_ONLY=1 outright. Left unset, the Assistant settings decide (the AI is on once a key is saved)."""
    return env.get("NOVA_LOCAL_ONLY", "").strip() == "1"


def default_answerer():
    """Answerer built from NOVA's own saved settings (for the stand-alone launcher); None if they can't be opened."""
    try:
        from core.db import Database
        from core.secrets import SecretStore
        from core.settings import Settings
        return Answerer.from_settings(Settings(Database()), SecretStore())
    except Exception:                                     # noqa: BLE001 — no database/keyring: the assistant still works without AI
        return None
