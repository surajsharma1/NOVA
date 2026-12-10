"""AI assistant over OpenAI-compatible chat APIs (OpenRouter, Gemini, Groq, Mistral, Cerebras, custom/local).
Text you type (plus meeting context you allow) goes to the provider YOU choose; nothing else is sent.
Keys come from SecretStore and never appear in errors, logs or UI payloads."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

PROVIDERS = {
    "openrouter": {"name": "OpenRouter", "base": "https://openrouter.ai/api/v1",
                   "model": "meta-llama/llama-3.3-70b-instruct:free", "keyUrl": "https://openrouter.ai/keys"},
    "gemini": {"name": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "model": "gemini-2.0-flash", "keyUrl": "https://aistudio.google.com/apikey"},
    "groq": {"name": "Groq", "base": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile",
             "keyUrl": "https://console.groq.com/keys"},
    "mistral": {"name": "Mistral", "base": "https://api.mistral.ai/v1", "model": "mistral-small-latest",
                "keyUrl": "https://console.mistral.ai/api-keys"},
    "cerebras": {"name": "Cerebras", "base": "https://api.cerebras.ai/v1", "model": "llama-3.3-70b",
                 "keyUrl": "https://cloud.cerebras.ai"},
    "custom": {"name": "Custom / local (OpenAI-compatible)", "base": "", "model": "", "keyUrl": ""},
}
DEFAULT_CONFIG = {"provider": "openrouter", "models": {}, "customBase": "", "fallback": True,
                  "stt": {"provider": "groq", "model": "", "language": "en"},   # "en" or "hi" only: never automatic detection
                  "saveToNotes": True, "saveTranscript": False}
BUSY = "Still answering the previous question"
ANSWER_STYLES = ("brief", "detailed")
_PROMPT = (
    "You are a discreet real-time copilot for the user during job interviews and work meetings. You may see the meeting "
    "title, agenda, the user's prep notes, their live notes and a transcript where 'Them' is the other side and 'Me' is the user. "
    "The user's message is usually a question 'Them' just asked (speech-to-text can mishear words, so use the transcript and the "
    "context to work out what was really meant) or something the user typed. "
    "Write the answer the user can say aloud: professional, confident and specific to the question and to the context you were "
    "given, in the first person, with no filler and no markdown symbols. Never invent facts about the user: when the context does "
    "not say, answer in general terms or say what is unknown. Do not give advice about how to behave. ")
_FORMATS = {
    "brief": "Reply in plain text as two lines: 'Question: ' the question in clear words; 'Answer: ' two or three sentences, "
             "about 45 words at most.",
    "detailed": "Reply in plain text as three lines: 'Question: ' the question in clear words; 'What it means: ' one plain "
                "sentence on what they want to know; 'Answer: ' a complete answer of about 90 words at most.",
}


def system_prompt(style: str = "brief") -> str:
    return _PROMPT + _FORMATS.get(style, _FORMATS["brief"])


UA = "NOVA/1.0 (local desktop app)"   # providers behind Cloudflare reject urllib's default agent with 403/1010


class AiError(Exception):
    """Message is safe to show; `kind` is rate | auth | server | network | model | bad."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def check_base(url: str) -> str:
    """https only (plain http just for localhost/loopback, e.g. Ollama); no credentials or queries."""
    u = urlparse((url or "").strip())
    loop = u.hostname in ("localhost", "127.0.0.1", "::1")
    if u.scheme not in ("https", "http") or (u.scheme == "http" and not loop) or not u.hostname \
            or u.username or u.password or u.query or u.fragment:
        raise AiError("bad", "Base URL must be https:// (or http://localhost for a local model)")
    return url.strip().rstrip("/")


def validate_config(c) -> dict:
    if not isinstance(c, dict):
        raise AiError("bad", "Configuration must be an object")
    out = json.loads(json.dumps(DEFAULT_CONFIG))
    if c.get("provider") is not None:
        if c["provider"] not in PROVIDERS:
            raise AiError("bad", "Unknown provider")
        out["provider"] = c["provider"]
    models = c.get("models", {})
    if not isinstance(models, dict) or not all(k in PROVIDERS and isinstance(v, str) and len(v) <= 200 for k, v in models.items()):
        raise AiError("bad", "Invalid model settings")
    out["models"] = {k: v.strip() for k, v in models.items() if v.strip()}
    if c.get("customBase"):
        out["customBase"] = check_base(c["customBase"])
    for k in ("fallback", "saveToNotes", "saveTranscript"):
        if k in c:
            if not isinstance(c[k], bool):
                raise AiError("bad", f"'{k}' must be true or false")
            out[k] = c[k]
    stt = c.get("stt", {})
    if isinstance(stt, dict):
        if stt.get("provider", out["stt"]["provider"]) not in PROVIDERS:
            raise AiError("bad", "Unknown speech-to-text provider")
        for k in ("provider", "model", "language"):
            if isinstance(stt.get(k), str) and len(stt[k]) <= 100:
                out["stt"][k] = stt[k].strip()
        if out["stt"].get("language") not in ("en", "hi"):      # only English and Hindi exist: anything else (blank = auto, a stale value) becomes English
            out["stt"]["language"] = "en"
    return out


def provider_base(pid: str, cfg: dict) -> str:
    return check_base(cfg["customBase"]) if pid == "custom" else PROVIDERS[pid]["base"]


def provider_model(pid: str, cfg: dict) -> str:
    return cfg["models"].get(pid) or PROVIDERS[pid]["model"]


def _http_error(code: int, body: str) -> AiError:
    msg = ""
    try:
        err = json.loads(body).get("error", {})
        msg = err.get("message", "") if isinstance(err, dict) else str(err)
    except (ValueError, AttributeError):
        pass
    msg = (msg or "").strip()[:200]
    if code == 401 or (code == 403 and msg):
        return AiError("auth", "The API key was rejected. Check it in Assistant → Setup.")
    if code == 403:   # no JSON error body: a firewall/CDN block, not a key problem
        return AiError("bad", "The provider's firewall blocked the request (403). Try again, or switch provider.")
    if code == 429:
        return AiError("rate", "Rate limit or free quota reached. Try another model or provider.")
    low = msg.lower()
    if code in (400, 404) and "model" in low and any(w in low for w in ("not exist", "not found", "decommission", "deprecated", "no access", "unsupported")):
        return AiError("model", f"Model unavailable: {msg}")
    if code == 404:
        return AiError("bad", f"Model or endpoint not found{': ' + msg if msg else ''}")
    if code >= 500:
        return AiError("server", f"The provider had a problem ({code}).")
    return AiError("bad", msg or f"Request failed ({code})")


def chat_stream(base: str, key: str, model: str, messages: list, opener=urllib.request.urlopen, timeout=60):
    """Yield text deltas from POST {base}/chat/completions (SSE)."""
    req = urllib.request.Request(
        f"{base}/chat/completions", method="POST",
        data=json.dumps({"model": model, "messages": messages, "stream": True, "temperature": 0.4,
                         "max_tokens": 900}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}", "X-Title": "NOVA", "User-Agent": UA})
    try:
        resp = opener(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise _http_error(e.code, e.read(2000).decode(errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError):
        raise AiError("network", f"Could not reach {urlparse(base).hostname}. Check your connection.")
    with resp:
        for raw in resp:
            line = raw.decode(errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            if "error" in obj:
                raise _http_error(int(obj["error"].get("code", 500)) if str(obj["error"].get("code", "")).isdigit() else 500,
                                  json.dumps(obj))
            for choice in obj.get("choices", []):
                text = (choice.get("delta") or {}).get("content")
                if text:
                    yield text


def list_models_info(base: str, key: str, opener=urllib.request.urlopen) -> list:
    """[{id, free}] from GET {base}/models. `free` is only known for OpenRouter (pricing 0 / ':free')."""
    req = urllib.request.Request(f"{base}/models", headers={"Authorization": f"Bearer {key}", "User-Agent": UA})
    try:
        with opener(req, timeout=20) as r:
            data = json.loads(r.read(4_000_000))
    except urllib.error.HTTPError as e:
        raise _http_error(e.code, e.read(2000).decode(errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise AiError("network", "Could not load the model list")
    out = []
    for m in (data.get("data") if isinstance(data, dict) else data) or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        pr = m.get("pricing") if isinstance(m.get("pricing"), dict) else {}
        free = str(m["id"]).endswith(":free") or (pr.get("prompt") in ("0", 0) and pr.get("completion") in ("0", 0))
        out.append({"id": str(m["id"]).removeprefix("models/"), "free": bool(free)})
    return sorted(out, key=lambda x: x["id"])


def list_models(base: str, key: str, opener=urllib.request.urlopen) -> list:
    return [m["id"] for m in list_models_info(base, key, opener)]


# Anything matching this is not a chat model (speech, embeddings, safety filters, image/video generation...)
NON_CHAT = re.compile(r"embed|whisper|tts|guard|safety|moderat|rerank|dall|flux|diffusion|imagen|veo|speech|audio|transcri|ocr|aqa|image|live|robot|playai|orpheus|lyria|music|video|sora", re.I)
UNSTABLE = re.compile(r"preview|exp|beta|thinking|-0\d{2,}$|\d{4}-\d\d-\d\d", re.I)
PREFER = {   # best first; first pattern that matches a chat model wins
    "groq": [r"llama-3\.3-70b", r"gpt-oss-120b", r"llama-?4", r"kimi", r"qwen", r"gpt-oss-20b", r"llama-3\.1-70b", r"llama-3\.1-8b", r"llama"],
    "gemini": [r"^gemini-flash-latest$", r"^gemini-2\.5-flash$", r"^gemini-2\.0-flash$", r"^gemini-[\d.]+-flash$", r"flash", r"^gemini"],
    "openrouter": [r"^openrouter/free$", r"llama-3\.3-70b", r"gpt-oss-120b", r"gemma", r"deepseek", r"qwen", r"gemini", r"mistral", r"llama", r"nemotron-3-super"],
    "mistral": [r"^mistral-small-latest$", r"^mistral-medium-latest$", r"^open-mistral-nemo", r"^ministral", r"^mistral"],
    "cerebras": [r"llama-?3\.3-70b", r"gpt-oss-120b", r"qwen", r"llama"],
}


def pick_model(pid: str, models: list, exclude=()) -> str | None:
    """Choose a sensible chat model from a provider's list (free ones only for OpenRouter when available)."""
    items = [m for m in models if m["id"] not in exclude and not NON_CHAT.search(m["id"])]
    if pid == "openrouter" and any(m["free"] for m in items):
        items = [m for m in items if m["free"]]
    for pat in PREFER.get(pid, []):
        hit = [m["id"] for m in items if re.search(pat, m["id"], re.I)]
        if hit:
            return sorted(hit, key=lambda i: (bool(UNSTABLE.search(i)), len(i), i))[0]
    return sorted((m["id"] for m in items), key=lambda i: (bool(UNSTABLE.search(i)), len(i), i))[0] if items else None


def pick_stt(models: list) -> str | None:
    ids = [m["id"] for m in models if "whisper" in m["id"].lower()]
    for pat in (r"whisper-large-v3-turbo", r"whisper-large-v3", r"whisper"):
        hit = [i for i in ids if re.search(pat, i)]
        if hit:
            return sorted(hit, key=len)[0]
    return None


class ModelResolver:
    """Remembers each provider's model list and automatic pick (settings key `ai_models`).
    Effective model = your explicit choice > automatic pick > built-in default."""

    def __init__(self, settings, secrets, lister=list_models_info, clock=time.time):
        self._settings, self._secrets, self._lister, self._clock = settings, secrets, lister, clock

    def _all(self) -> dict:
        try:
            v = json.loads(self._settings.get("ai_models") or "{}")
            return v if isinstance(v, dict) else {}
        except ValueError:
            return {}

    def entry(self, pid: str) -> dict:
        return self._all().get(pid) or {"models": [], "auto": "", "stt": "", "at": 0}

    def refresh(self, pid: str, cfg: dict, key: str | None = None, exclude=()) -> dict:
        """Ask the provider what it offers and pick automatically. Raises AiError (auth/network/...)."""
        key = key or self._secrets.get(f"key:{pid}")
        if not key:
            raise AiError("auth", "Add an API key first")
        models = self._lister(provider_base(pid, cfg), key)
        e = {"models": models, "auto": pick_model(pid, models, exclude) or "", "stt": pick_stt(models) or "", "at": self._clock()}
        allv = self._all()
        allv[pid] = e
        self._settings.set("ai_models", json.dumps(allv))
        return e

    def model_for(self, pid: str, cfg: dict, exclude=()) -> str:
        override = cfg["models"].get(pid)
        if override and override not in exclude:
            return override
        e = self.entry(pid)
        if (not e["auto"] or e["auto"] in exclude) and self._secrets.has(f"key:{pid}"):
            try:
                e = self.refresh(pid, cfg, exclude=exclude)
            except AiError:
                pass  # offline etc.: fall back to the default below
        return e["auto"] or PROVIDERS[pid]["model"]

    def stt_model(self, cfg: dict) -> str:
        pid = cfg["stt"]["provider"]
        return cfg["stt"].get("model") or self.entry(pid)["stt"] or "whisper-large-v3-turbo"


class AiService:
    MAX_HISTORY = 20

    def __init__(self, get_config, secrets, context_fn=lambda: "", transcript_fn=lambda n: "",
                 on_exchange=lambda q, a: None, stream=chat_stream, resolver=None, style_fn=lambda: "brief"):
        self._cfg, self._secrets, self._context, self._tail, self._style = get_config, secrets, context_fn, transcript_fn, style_fn
        self._resolver = resolver
        self._on_exchange, self._stream = on_exchange, stream
        self.history, self._jobs, self._lock, self._next = [], {}, threading.Lock(), 1

    def configured(self) -> list:
        return [p for p in PROVIDERS if p != "custom" and self._secrets.has(f"key:{p}")] + \
               (["custom"] if self._secrets.has("key:custom") else [])

    def order(self, cfg) -> list:
        have = self.configured()
        first = cfg["provider"] if cfg["provider"] in have else None
        seq = ([first] if first else []) + ([p for p in have if p != first] if cfg["fallback"] else [])
        return seq

    def send(self, text: str, use_transcript: bool = False) -> int:
        text = (text or "").strip()
        if not text or len(text) > 8000:
            raise AiError("bad", "Type a question (up to 8000 characters)")
        cfg = self._cfg()
        seq = self.order(cfg)
        if not seq:
            raise AiError("auth", "Add an API key first (Assistant → Setup)")
        with self._lock:
            if any(j["status"] == "running" for j in self._jobs.values()):
                raise AiError("bad", BUSY)
            jid, self._next = self._next, self._next + 1
            job = {"status": "running", "text": "", "error": "", "provider": "", "model": "", "stop": threading.Event(), "question": text}
            self._jobs[jid] = job
        ctx = self._context()
        tr = self._tail(3500) if use_transcript else ""
        system = system_prompt(self._style()) + (f"\n\n--- Meeting context ---\n{ctx}" if ctx else "") + \
                 (f"\n\n--- Recent transcript ---\n{tr}" if tr else "")
        messages = [{"role": "system", "content": system}, *self.history[-self.MAX_HISTORY:],
                    {"role": "user", "content": text}]
        threading.Thread(target=self._run, args=(job, cfg, seq, messages, text), daemon=True, name=f"ai-{jid}").start()
        return jid

    def _run(self, job, cfg, seq, messages, question):
        last = None
        for pid in seq:
            if job["stop"].is_set():
                break
            try:
                base = provider_base(pid, cfg)
                key = self._secrets.get(f"key:{pid}")
                tried = []
                while True:   # a model that vanished is replaced automatically (once per model) and retried
                    model = self._resolver.model_for(pid, cfg, exclude=tried) if self._resolver else provider_model(pid, cfg)
                    job["provider"], job["model"] = PROVIDERS[pid]["name"], model
                    try:
                        for piece in self._stream(base, key, model, messages):
                            job["text"] += piece
                            if job["stop"].is_set():
                                break
                        break
                    except AiError as e:
                        if e.kind != "model" or job["text"] or not self._resolver or len(tried) >= 2:
                            raise
                        tried.append(model)
                        self._resolver.refresh(pid, cfg, key=key, exclude=tried)
                last = None
                break
            except AiError as e:
                last = e
                if job["text"] or e.kind not in ("rate", "server", "network"):
                    break  # can't fall back after output started, or the problem isn't provider-specific
            except Exception as e:  # noqa: BLE001
                last = AiError("bad", f"Unexpected error: {type(e).__name__}")
                break
        if job["stop"].is_set():
            job["status"] = "stopped"
        elif last:
            job["error"], job["status"] = str(last), "failed"
        else:
            job["status"] = "done"
        if job["text"] and job["status"] in ("done", "stopped"):
            self.history += [{"role": "user", "content": question}, {"role": "assistant", "content": job["text"]}]
            self.history = self.history[-self.MAX_HISTORY * 2:]
            self._on_exchange(question, job["text"])

    def current(self):
        """The answer being written right now (whoever asked for it), as {jobId, question}; None when idle."""
        with self._lock:
            return next(({"jobId": jid, "question": j["question"]} for jid, j in self._jobs.items() if j["status"] == "running"), None)

    def poll(self, jid: int) -> dict:
        j = self._jobs.get(jid)
        if not j:
            raise AiError("bad", "No such request")
        return {"status": j["status"], "text": j["text"], "error": j["error"], "provider": j["provider"], "model": j["model"]}

    def stop(self, jid: int) -> None:
        if jid in self._jobs:
            self._jobs[jid]["stop"].set()

    def clear(self) -> None:
        self.history = []
