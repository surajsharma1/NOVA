"""API handlers for the AI assistant, dictation/live transcription and its configuration."""
import json
import time

from core import ai as ai_mod
from core.ai import AiError, AiService, ModelResolver, PROVIDERS, list_models_info, validate_config
from core.answers import AnswerPrefs, AutoAnswer
from core.bridge import ApiError, _bool, _int, _str
from core.recording import discover_audio
from core.transcribe import Dictation, ListenService, TranscriptBuffer, make_stt


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n] + " …"


def register(reg, db, settings, secrets, meeting, buffer=None, ai_service=None, listen=None, dictation=None, lister=None):
    buffer = buffer or TranscriptBuffer()

    def config() -> dict:
        raw = settings.get("ai_config")
        try:
            return validate_config(json.loads(raw)) if raw else validate_config({})
        except (ValueError, AiError):
            return validate_config({})

    def context() -> str:
        st = meeting.state()
        if st["sessionId"] is None:
            return ""
        prep = meeting.prep(st["sessionId"])
        sess = meeting.session(st["sessionId"])
        parts = [f"Meeting: {st['title']}"]
        if prep["agenda"]:
            parts.append("Agenda:\n" + _clip(prep["agenda"], 2500))
        if prep["context"]:
            parts.append("Background:\n" + _clip(prep["context"], 2500))
        for n in prep["notes"][:6]:
            parts.append(f"Prep note “{n['title'] or 'Untitled'}”:\n" + _clip(n["body"], 2000))
        if sess["notes"]:
            parts.append("User's live notes:\n" + "\n".join(f"- {n['text']}" for n in sess["notes"][-12:]))
        return "\n\n".join(parts)

    def on_exchange(q: str, a: str):
        sid = meeting.state()["sessionId"]
        if sid is not None:
            db.execute("INSERT INTO meeting_ai(session_id, question, answer, created_at) VALUES (?,?,?,?)",
                       (sid, q, a, time.time()))

    resolver = ModelResolver(settings, secrets, lister or list_models_info)
    answer_prefs = AnswerPrefs(settings)
    ai = ai_service or AiService(config, secrets, context, buffer.tail, on_exchange, resolver=resolver,
                                 style_fn=lambda: answer_prefs.get()["length"])
    stt_factory = lambda: make_stt(config(), secrets, resolver=resolver)  # noqa: E731
    listen = listen or ListenService(stt_factory, discover_audio, buffer)
    dictation = dictation or Dictation(stt_factory, discover_audio)
    AutoAnswer(answer_prefs, buffer, ai, lambda: any(listen.state()["listening"].values()))

    def provider_row(k, v, cfg):
        e = resolver.entry(k)
        has = secrets.has(f"key:{k}")
        override = cfg["models"].get(k, "")
        return {"id": k, "name": v["name"], "keyUrl": v["keyUrl"], "hasKey": has, "override": override,
                "auto": e["auto"], "modelCount": len(e["models"]),
                "model": override or e["auto"] or v["model"], "sttAuto": e["stt"]}

    def providers(p):
        cfg = config()
        return {"providers": [provider_row(k, v, cfg) for k, v in PROVIDERS.items()], "config": cfg,
                "keyStore": secrets.backend_name}

    def set_key(p):
        pid, key = _str(p, "provider"), _str(p, "key").strip()
        if pid not in PROVIDERS:
            raise ApiError("Unknown provider")
        if not key or len(key) > 500 or any(c.isspace() for c in key):
            raise ApiError("That doesn't look like an API key")
        cfg = config()
        note = ""
        try:   # check the key AND discover the models in one request; a rejected key is never stored
            resolver.refresh(pid, cfg, key=key)
        except AiError as e:
            if e.kind in ("auth", "bad") and pid != "custom":
                raise
            note = "Saved, but I couldn't reach the provider to pick a model yet — I'll try again when you ask a question."
        secrets.set(f"key:{pid}", key)
        return {**providers(p), "note": note}

    def remove_key(p):
        pid = _str(p, "provider")
        if pid not in PROVIDERS:
            raise ApiError("Unknown provider")
        secrets.delete(f"key:{pid}")
        return providers(p)

    def set_config(p):
        cfg = validate_config(p.get("config"))
        settings.set("ai_config", json.dumps(cfg))
        return providers(p)

    def models(p):
        pid = _str(p, "provider")
        if pid not in PROVIDERS or not secrets.has(f"key:{pid}"):
            raise ApiError("Add an API key for this provider first")
        cfg = config()
        e = resolver.refresh(pid, cfg) if p.get("refresh") else resolver.entry(pid)
        if not e["models"]:
            e = resolver.refresh(pid, cfg)
        override = cfg["models"].get(pid, "")
        return {"models": e["models"], "auto": e["auto"], "override": override, "effective": override or e["auto"]}

    def context_info(p):
        """What the assistant is looking at right now (shown in the pill and on the Meeting page)."""
        cfg = config()
        order = ai.order(cfg)
        st = meeting.state()
        info = {"ready": bool(order), "provider": PROVIDERS[order[0]]["name"] if order else "", "model": "", "meeting": st["state"] != "idle",
                "agenda": False, "context": False, "prepNotes": 0, "liveNotes": 0, "transcriptLines": buffer.total(),
                "listening": any(listen.state()["listening"].values())}
        if order:
            info["model"] = resolver.model_for(order[0], cfg)
        if st["sessionId"] is not None:
            prep, sess = meeting.prep(st["sessionId"]), meeting.session(st["sessionId"])
            info.update(agenda=bool(prep["agenda"]), context=bool(prep["context"]), prepNotes=len(prep["notes"]), liveNotes=len(sess["notes"]))
        return info

    reg("ai.context", context_info)
    reg("ai.providers", providers)
    reg("ai.setKey", set_key)
    reg("ai.removeKey", remove_key)
    reg("ai.config.set", set_config)
    reg("ai.models", models)
    reg("ai.send", lambda p: {"jobId": ai.send(_str(p, "text"), bool(p.get("transcript", False)))})
    reg("ai.poll", lambda p: ai.poll(_int(p, "jobId")))
    reg("ai.stop", lambda p: ai.stop(_int(p, "jobId")))
    reg("ai.current", lambda p: ai.current())
    reg("ai.clear", lambda p: ai.clear())
    reg("ai.answerPrefs.get", lambda p: answer_prefs.get())
    reg("ai.answerPrefs.set", lambda p: answer_prefs.set(p.get("prefs")))
    reg("ai.history", lambda p: ai.history)
    # live transcription ("Them" = system sound, "Me" = microphone) + one-shot dictation
    reg("ai.listen.start", lambda p: listen.start(bool(p.get("them", True)), bool(p.get("me", False))))
    reg("ai.listen.stop", lambda p: listen.stop())
    reg("ai.listen.state", lambda p: listen.state())
    reg("ai.transcript", lambda p: {"lines": buffer.lines(_int(p, "since") if "since" in p else 0), "total": buffer.total()})
    reg("ai.transcript.clear", lambda p: buffer.clear())
    reg("ai.dictate.start", lambda p: {"jobId": dictation.start()})
    reg("ai.dictate.poll", lambda p: dictation.poll(_int(p, "jobId")))
    reg("ai.dictate.stop", lambda p: dictation.stop(_int(p, "jobId")))
    return {"config": config, "buffer": buffer, "listen": listen}
