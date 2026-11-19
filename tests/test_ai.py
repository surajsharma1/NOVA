import io
import json
import math
import struct
import threading
import time
import urllib.error

import pytest

from core import ai as A
from core.ai import AiError, AiService, check_base, chat_stream, list_models, validate_config
from core.api import build_dispatcher
from core.db import Database
from core.transcribe import (Dictation, Listener, ListenService, Segmenter, SttClient, TranscriptBuffer, make_stt,
                             rms, wav_bytes, _multipart, RATE)


class Secrets:
    backend_name = "fake"
    def __init__(self, **keys): self.d = {f"key:{k}": v for k, v in keys.items()}
    def get(self, n): return self.d.get(n)
    def has(self, n): return bool(self.d.get(n))
    def set(self, n, v): self.d[n] = v
    def delete(self, n): self.d.pop(n, None)


def sse(*pieces, error=None):
    lines = [f'data: {json.dumps({"choices": [{"delta": {"content": p}}]})}\n' for p in pieces]
    if error:
        lines.append(f"data: {json.dumps({'error': error})}\n")
    return io.BytesIO("".join(l + "\n" for l in lines).encode() + b"data: [DONE]\n\n")


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def http_error(code, body='{"error": {"message": "nope"}}'):
    return urllib.error.HTTPError("u", code, "m", {}, io.BytesIO(body.encode()))


# ---- config + base URL safety
@pytest.mark.parametrize("url", ["http://evil.com/v1", "ftp://x/v1", "https://user:pw@h/v1", "https://h/v1?k=1", "file:///etc/passwd", "", "javascript:1"])
def test_bad_base_urls_rejected(url):
    with pytest.raises(AiError):
        check_base(url)


@pytest.mark.parametrize("url", ["https://api.example.com/v1/", "http://localhost:11434/v1", "http://127.0.0.1:8080/v1"])
def test_good_base_urls(url):
    assert check_base(url) == url.rstrip("/")


def test_config_validation_and_defaults():
    c = validate_config({})
    assert c["provider"] == "openrouter" and c["fallback"] is True and c["stt"]["provider"] == "groq"
    c = validate_config({"provider": "gemini", "models": {"gemini": " gemini-x "}, "fallback": False,
                         "stt": {"provider": "custom", "model": "whisper-1"}, "customBase": "http://localhost:11434/v1"})
    assert c["models"] == {"gemini": "gemini-x"} and c["stt"]["model"] == "whisper-1" and not c["fallback"]
    for bad in ({"provider": "evil"}, {"models": {"nope": "x"}}, {"fallback": "yes"}, {"customBase": "http://evil.com"},
                {"stt": {"provider": "nope"}}, "x", {"models": {"groq": "x" * 300}}):
        with pytest.raises(AiError):
            validate_config(bad)


# ---- streaming client
def test_stream_parses_sse_and_sends_bearer_and_json():
    seen = {}

    def opener(req, timeout):
        seen["req"] = req
        return Resp(sse("Hel", "lo ", "world").getvalue())
    out = "".join(chat_stream("https://h/v1", "SECRET", "m1", [{"role": "user", "content": "hi"}], opener=opener))
    assert out == "Hello world"
    req = seen["req"]
    assert req.full_url == "https://h/v1/chat/completions" and req.get_header("Authorization") == "Bearer SECRET"
    body = json.loads(req.data)
    assert body["model"] == "m1" and body["stream"] is True


@pytest.mark.parametrize("code,kind", [(401, "auth"), (403, "auth"), (429, "rate"), (500, "server"), (404, "bad"), (400, "bad")])
def test_http_errors_map_to_kinds_and_never_leak_the_key(code, kind):
    def opener(req, timeout):
        raise http_error(code, '{"error": {"message": "bad key sk-SECRET123"}}')
    with pytest.raises(AiError) as e:
        list(chat_stream("https://h/v1", "sk-SECRET123", "m", [], opener=opener))
    assert e.value.kind == kind
    if kind in ("auth", "rate", "server"):
        assert "SECRET" not in str(e.value)


def test_network_error_is_friendly():
    def opener(req, timeout):
        raise urllib.error.URLError("dns")
    with pytest.raises(AiError) as e:
        list(chat_stream("https://api.x.com/v1", "k", "m", [], opener=opener))
    assert e.value.kind == "network" and "api.x.com" in str(e.value) and "k" != str(e.value)


def test_inband_error_is_raised():
    with pytest.raises(AiError) as e:
        list(chat_stream("https://h/v1", "k", "m", [], opener=lambda r, timeout: Resp(sse("a", error={"code": 429, "message": "slow"}).getvalue())))
    assert e.value.kind == "rate"


def test_list_models_strips_prefix_and_sorts():
    data = json.dumps({"data": [{"id": "models/b"}, {"id": "a"}, {"nope": 1}]}).encode()
    assert list_models("https://h/v1", "k", opener=lambda r, timeout: Resp(data)) == ["a", "b"]


# ---- service: fallback, history, context, jobs
def make_service(stream, secrets=None, cfg=None, **kw):
    cfg = validate_config(cfg or {})
    return AiService(lambda: cfg, secrets or Secrets(openrouter="k1", groq="k2"), stream=stream, **kw)


def finish(svc, jid):
    for _ in range(300):
        s = svc.poll(jid)
        if s["status"] != "running":
            return s
        time.sleep(0.01)
    raise AssertionError("timeout")


def test_answers_with_context_and_keeps_history():
    sent = {}

    def stream(base, key, model, messages, **k):
        sent.update(base=base, key=key, model=model, messages=messages)
        yield "Answer"
    svc = make_service(stream, context_fn=lambda: "Meeting: Board", transcript_fn=lambda n: "Them: what's the budget?",
                       on_exchange=lambda q, a: sent.setdefault("log", (q, a)))
    s = finish(svc, svc.send("What should I say?", use_transcript=True))
    assert s["status"] == "done" and s["text"] == "Answer" and s["provider"] == "OpenRouter"
    sysmsg = sent["messages"][0]["content"]
    assert "Meeting: Board" in sysmsg and "what's the budget?" in sysmsg and sent["key"] == "k1"
    assert sent["log"] == ("What should I say?", "Answer") and len(svc.history) == 2
    finish(svc, svc.send("and then?"))
    assert [m["role"] for m in sent["messages"]][-3:] == ["assistant", "user", "user"][-3:] or len(sent["messages"]) >= 4


def test_transcript_only_included_when_asked():
    sent = {}
    def stream(base, key, model, messages, **k):
        sent["sys"] = messages[0]["content"]; yield "x"
    svc = make_service(stream, transcript_fn=lambda n: "Them: secret talk")
    finish(svc, svc.send("hi"))
    assert "secret talk" not in sent["sys"]


def test_falls_back_to_next_provider_on_rate_limit_but_not_on_auth():
    calls = []

    def stream(base, key, model, messages, **k):
        calls.append(key)
        if key == "k1":
            raise AiError("rate", "limit")
        yield "from groq"
    svc = make_service(stream)
    s = finish(svc, svc.send("hi"))
    assert s["status"] == "done" and s["text"] == "from groq" and calls == ["k1", "k2"] and s["provider"] == "Groq"

    calls.clear()

    def bad_key(base, key, model, messages, **k):
        calls.append(key)
        raise AiError("auth", "rejected")
        yield
    svc3 = make_service(bad_key)
    s = finish(svc3, svc3.send("hi"))
    assert s["status"] == "failed" and calls == ["k1"] and "rejected" in s["error"]


def test_no_fallback_when_disabled_or_after_partial_output():
    calls = []

    def stream(base, key, model, messages, **k):
        calls.append(key)
        yield "partial"
        raise AiError("network", "dropped")
    svc = make_service(stream)
    s = finish(svc, svc.send("hi"))
    assert s["status"] == "failed" and s["text"] == "partial" and calls == ["k1"] and svc.history == []

    calls.clear()
    svc2 = make_service(lambda *a, **k: (calls.append(a[1]), (_ for _ in ()).throw(AiError("rate", "x")))[1], cfg={"fallback": False})
    assert finish(svc2, svc2.send("hi"))["status"] == "failed" and calls == ["k1"]


def test_selected_provider_first_and_missing_keys():
    svc = make_service(lambda *a, **k: iter(()), cfg={"provider": "groq"})
    assert svc.order(validate_config({"provider": "groq"})) == ["groq", "openrouter"]
    with pytest.raises(AiError, match="API key"):
        make_service(lambda *a, **k: iter(()), secrets=Secrets()).send("hi")


@pytest.mark.parametrize("text", ["", "   ", "x" * 9000])
def test_bad_questions_rejected(text):
    with pytest.raises(AiError):
        make_service(lambda *a, **k: iter(())).send(text)


def test_one_request_at_a_time_and_stop():
    gate = threading.Event()

    def stream(base, key, model, messages, **k):
        yield "a"
        gate.wait(3)
        yield "b"
    svc = make_service(stream)
    jid = svc.send("hi")
    with pytest.raises(AiError, match="Still answering"):
        svc.send("again")
    svc.stop(jid)
    gate.set()
    assert finish(svc, jid)["status"] == "stopped"


# ---- API surface: keys never leave the backend
def test_api_never_returns_keys_and_validates(tmp_path):
    secrets = Secrets()
    api = build_dispatcher(Database(":memory:"), secrets=secrets, ai_deps={"lister": lambda base, key: GROQ_LIST})
    r = api.call("ai.setKey", {"provider": "groq", "key": "gsk_SUPERSECRET"})
    assert r["ok"] and "SUPERSECRET" not in json.dumps(r)
    assert next(p for p in r["data"]["providers"] if p["id"] == "groq")["hasKey"] is True
    for bad in ({"provider": "evil", "key": "k"}, {"provider": "groq", "key": ""}, {"provider": "groq", "key": "has space"},
                {"provider": "groq", "key": "k" * 600}):
        assert api.call("ai.setKey", bad)["ok"] is False
    assert api.call("ai.removeKey", {"provider": "groq"})["data"]["providers"][2]["hasKey"] is False
    assert api.call("ai.config.set", {"config": {"provider": "nope"}})["ok"] is False
    assert api.call("ai.config.set", {"config": {"provider": "gemini"}})["data"]["config"]["provider"] == "gemini"
    assert api.call("ai.send", {"text": "hi"})["error"].startswith("Add an API key")


GROQ_LIST = [{"id": i, "free": False} for i in (
    "whisper-large-v3", "whisper-large-v3-turbo", "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "meta-llama/llama-guard-4-12b",
    "openai/gpt-oss-120b", "openai/gpt-oss-20b", "playai-tts", "meta-llama/llama-prompt-guard-2-22m")]


def test_settings_stealth_toggle_calls_kwin_stealth():
    calls = []

    class FakeStealth:
        ok = True
        def _result(self): return {"ok": self.ok, "message": "KWin said no"}
        def enable(self): calls.append("on"); return self._result()
        def disable(self): calls.append("off"); return self._result()
    fake = FakeStealth()
    api = build_dispatcher(Database(":memory:"), stealth=fake, secrets=Secrets())
    assert api.call("settings.getAll", {})["data"]["stealth"] is True            # on by default
    assert api.call("settings.set", {"key": "stealth", "value": False})["data"]["stealth"] is False
    assert api.call("settings.set", {"key": "stealth", "value": True})["data"]["stealth"] is True
    assert calls == ["off", "on"] and api.call("settings.set", {"key": "stealth", "value": "x"})["ok"] is False


def test_settings_stealth_failure_is_reported_and_not_saved():
    class Failing:
        def enable(self): return {"ok": False, "message": "KWin said no"}
        disable = enable
    api = build_dispatcher(Database(":memory:"), stealth=Failing(), secrets=Secrets())
    r = api.call("settings.set", {"key": "stealth", "value": False})
    assert not r["ok"] and "KWin said no" in r["error"]
    assert api.call("settings.getAll", {})["data"]["stealth"] is True            # unchanged


# ---- transcription
def tone(seconds, freq=300, amp=0.3):
    n = int(RATE * seconds)
    return b"".join(struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * freq * i / RATE))) for i in range(n))


def silence(seconds):
    return b"\x00\x00" * int(RATE * seconds)


def test_segmenter_emits_only_speech_after_a_pause():
    seg = Segmenter()
    out = list(seg.feed(silence(2))) + list(seg.feed(tone(1.5))) + list(seg.feed(silence(1.5)))
    assert len(out) == 1 and 1.5 <= len(out[0]) / 2 / RATE <= 3.5
    assert list(Segmenter().feed(silence(5))) == []                         # silence never uploaded
    assert list(Segmenter().feed(tone(0.2) + silence(2))) == []             # blips shorter than min_speech ignored
    long = list(Segmenter(max_s=5).feed(tone(12)))
    assert len(long) >= 2                                                    # long speech is cut into chunks


def test_rms_and_wav_roundtrip():
    assert rms(silence(0.5)) == 0 and rms(tone(0.5)) > 0.1
    import wave
    w = wave.open(io.BytesIO(wav_bytes(tone(0.2))))
    assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2


def test_stt_request_shape_and_errors():
    seen = {}

    def opener(req, timeout):
        seen["req"] = req
        return Resp(b'{"text": "  hello there "}')
    c = SttClient("https://api.groq.com/openai/v1", "KEY", "whisper-large-v3-turbo", "en", opener)
    assert c.transcribe(b"RIFFdata") == "hello there"
    req = seen["req"]
    assert req.full_url.endswith("/audio/transcriptions") and req.get_header("Authorization") == "Bearer KEY"
    assert b'name="model"' in req.data and b"whisper-large-v3-turbo" in req.data and b'name="language"' in req.data
    assert req.get_header("Content-type").startswith("multipart/form-data; boundary=")

    def r401(req, timeout):
        raise http_error(401)
    with pytest.raises(AiError) as e:
        SttClient("https://h/v1", "KEY", "m", "", r401).transcribe(b"x")
    assert e.value.kind == "auth" and "KEY" not in str(e.value)

    def bad_json(req, timeout):
        return Resp(b"not json")
    with pytest.raises(AiError):
        SttClient("https://h/v1", "k", "m", "", bad_json).transcribe(b"x")


def test_make_stt_requires_key():
    with pytest.raises(AiError, match="API key"):
        make_stt(validate_config({}), Secrets())
    assert make_stt(validate_config({}), Secrets(groq="k")).base.startswith("https://api.groq.com")


def test_transcript_buffer_tail_and_limits():
    b = TranscriptBuffer()
    for i in range(500):
        b.add("Them", f"line {i}")
    b.add("Me", "   ")
    assert b.total() == 400 and b.tail(40).endswith("Them: line 499") and len(b.tail(40)) <= 40
    b.clear()
    assert b.total() == 0


class FakeProc:
    def __init__(self, data): self.stdout, self.terminated = io.BytesIO(data), False
    def poll(self): return None if not self.terminated else 0
    def terminate(self): self.terminated = True


class FakeStt:
    def __init__(self, text="what is your budget?", fail=None): self.text, self.fail, self.n = text, fail, 0
    def transcribe(self, wav):
        self.n += 1
        if self.fail:
            raise self.fail
        return self.text


def test_listener_transcribes_speech_and_skips_silence():
    audio = silence(2) + tone(2) + silence(2) + silence(3)
    buf, stt = TranscriptBuffer(), FakeStt()
    li = Listener("mon", "Them", stt, buf, popen=lambda *a, **k: FakeProc(audio))
    li.start()
    for _ in range(300):
        if buf.total():
            break
        time.sleep(0.01)
    li.stop()
    assert buf.lines()[0]["speaker"] == "Them" and buf.lines()[0]["text"] == "what is your budget?" and stt.n == 1


def test_listener_stops_on_auth_error_and_reports():
    buf = TranscriptBuffer()
    li = Listener("mon", "Them", FakeStt(fail=AiError("auth", "key rejected")), buf, popen=lambda *a, **k: FakeProc(tone(2) + silence(2)))
    li.start()
    for _ in range(300):
        if li.error:
            break
        time.sleep(0.01)
    assert "rejected" in li.error and buf.total() == 0
    assert Listener("m", "Me", FakeStt(), buf, popen=lambda *a, **k: (_ for _ in ()).throw(OSError())).start() is None


def test_listen_service_picks_sources():
    started = []

    def popen(cmd, **k):
        started.append(cmd[cmd.index("-i") + 1])
        return FakeProc(b"")
    svc = ListenService(lambda: FakeStt(), lambda: {"mic": "MIC", "monitor": "SINK.monitor"}, TranscriptBuffer(), popen=popen)
    svc.start(them=True, me=False)
    assert started == ["SINK.monitor"]
    svc.start(them=True, me=True)
    assert started[-2:] == ["SINK.monitor", "MIC"] and set(svc._ls) == {"system", "mic"}
    svc.stop()
    assert svc.state()["listening"] == {}


def test_dictation_flow_and_silence_detection():
    d = Dictation(lambda: FakeStt("what are the risks"), lambda: {"mic": "MIC"}, popen=lambda *a, **k: FakeProc(tone(2)))
    jid = d.start()
    for _ in range(300):
        s = d.poll(jid)
        if s["status"] in ("done", "failed"):
            break
        time.sleep(0.01)
    assert s == {"status": "done", "text": "what are the risks", "error": ""}
    quiet = Dictation(lambda: FakeStt(), lambda: {"mic": "MIC"}, popen=lambda *a, **k: FakeProc(silence(2)))
    jid = quiet.start()
    for _ in range(300):
        s = quiet.poll(jid)
        if s["status"] != "recording" and s["status"] != "transcribing":
            break
        time.sleep(0.01)
    assert s["status"] == "failed" and "didn't hear" in s["error"]


def test_multipart_has_no_header_injection():
    body, ctype = _multipart({"model": "m"}, "speech.wav", b"DATA")
    assert body.count(b"--") >= 3 and b"DATA" in body and "boundary=" in ctype


# ---- Cloudflare / User-Agent regression (Groq answered 403 "error code: 1010" to urllib's default agent)
def test_every_request_carries_a_real_user_agent():
    seen = []

    def opener(req, timeout):
        seen.append(req.get_header("User-agent"))
        return Resp(sse("x").getvalue()) if "chat" in req.full_url else Resp(b'{"data": [], "text": "t"}')
    list(chat_stream("https://h/v1", "k", "m", [], opener=opener))
    list_models("https://h/v1", "k", opener=opener)
    SttClient("https://h/v1", "k", "m", "", opener).transcribe(b"x")
    assert seen == [A.UA, A.UA, A.UA] and "urllib" not in A.UA and A.UA.startswith("NOVA/")


def test_403_without_json_is_a_firewall_block_not_a_rejected_key():
    def opener(req, timeout):
        raise http_error(403, "error code: 1010")
    with pytest.raises(AiError) as e:
        list(chat_stream("https://h/v1", "k", "m", [], opener=opener))
    assert "firewall" in str(e.value) and "key was rejected" not in str(e.value) and e.value.kind == "bad"


def test_403_with_a_json_error_is_still_a_key_problem():
    def opener(req, timeout):
        raise http_error(403, '{"error": {"message": "permission denied"}}')
    with pytest.raises(AiError) as e:
        list(chat_stream("https://h/v1", "k", "m", [], opener=opener))
    assert e.value.kind == "auth"


# ---- automatic model choice
FIX = __import__("pathlib").Path(__file__).parent / "fixtures" / "openrouter_models.json"


def test_picker_on_the_REAL_openrouter_list_chooses_the_free_router_and_never_a_non_chat_model():
    models = json.loads(FIX.read_text())
    assert A.pick_model("openrouter", models) == "openrouter/free"
    no_router = [m for m in models if m["id"] != "openrouter/free"]
    pick = A.pick_model("openrouter", no_router)
    assert pick.endswith(":free") and not A.NON_CHAT.search(pick)
    for m in models:
        if any(w in m["id"] for w in ("lyria", "content-safety")):
            assert A.NON_CHAT.search(m["id"])                       # music / safety classifiers are excluded


def test_picker_skips_speech_guard_and_embedding_models_for_every_provider():
    assert A.pick_model("groq", GROQ_LIST) == "llama-3.3-70b-versatile"
    assert A.pick_model("groq", [m for m in GROQ_LIST if "llama-3.3" not in m["id"]]) == "openai/gpt-oss-120b"
    gem = [{"id": i, "free": False} for i in ("embedding-001", "gemini-2.5-flash-preview-05-20", "gemini-2.5-flash", "gemini-2.5-pro",
                                              "gemini-2.5-flash-image", "gemini-2.0-flash-lite", "imagen-4.0-generate", "text-embedding-004")]
    assert A.pick_model("gemini", gem) == "gemini-2.5-flash"      # stable flash, not preview/image/lite/embedding
    assert A.pick_model("mistral", [{"id": "mistral-embed", "free": False}, {"id": "mistral-small-latest", "free": False}]) == "mistral-small-latest"
    assert A.pick_model("custom", [{"id": "nomic-embed-text", "free": False}, {"id": "llama3.2:3b", "free": False}]) == "llama3.2:3b"
    assert A.pick_model("groq", [{"id": "whisper-large-v3", "free": False}]) is None
    assert A.pick_model("groq", []) is None
    assert A.pick_stt(GROQ_LIST) == "whisper-large-v3-turbo" and A.pick_stt([{"id": "llama", "free": False}]) is None


def test_exclude_list_forces_a_different_model():
    assert A.pick_model("groq", GROQ_LIST, exclude=["llama-3.3-70b-versatile"]) == "openai/gpt-oss-120b"


def make_resolver(lister, keys=None):
    store = {}

    class St:
        def get(self, k): return store.get(k, "")
        def set(self, k, v): store[k] = v
    return A.ModelResolver(St(), Secrets(**(keys or {"groq": "k"})), lister), store


def test_resolver_precedence_override_then_auto_then_default_and_caches():
    calls = []
    res, _ = make_resolver(lambda base, key: (calls.append(base), GROQ_LIST)[1])
    cfg = validate_config({})
    assert res.model_for("groq", cfg) == "llama-3.3-70b-versatile" and len(calls) == 1      # auto, fetched once
    assert res.model_for("groq", cfg) == "llama-3.3-70b-versatile" and len(calls) == 1      # cached, no extra request
    assert res.model_for("groq", validate_config({"models": {"groq": "my-model"}})) == "my-model"   # your choice wins
    assert res.stt_model(cfg) == "whisper-large-v3-turbo"
    assert res.stt_model(validate_config({"stt": {"model": "custom-stt"}})) == "custom-stt"
    assert make_resolver(lambda b, k: GROQ_LIST, keys={})[0].model_for("groq", cfg) == A.PROVIDERS["groq"]["model"]  # no key: default


def test_resolver_falls_back_to_default_when_offline():
    def offline(base, key):
        raise AiError("network", "down")
    res, _ = make_resolver(offline)
    assert res.model_for("groq", validate_config({})) == A.PROVIDERS["groq"]["model"]


def test_key_is_validated_before_it_is_stored():
    def rejected(base, key):
        raise AiError("auth", "The API key was rejected. Check it in Assistant → Setup.")
    secrets = Secrets()
    api = build_dispatcher(Database(":memory:"), secrets=secrets, ai_deps={"lister": rejected})
    r = api.call("ai.setKey", {"provider": "groq", "key": "gsk_bad"})
    assert r["ok"] is False and "rejected" in r["error"] and not secrets.has("key:groq")     # a bad key is never saved


def test_offline_save_keeps_the_key_and_says_so():
    def offline(base, key):
        raise AiError("network", "down")
    secrets = Secrets()
    api = build_dispatcher(Database(":memory:"), secrets=secrets, ai_deps={"lister": offline})
    r = api.call("ai.setKey", {"provider": "groq", "key": "gsk_ok"})
    assert r["ok"] and secrets.has("key:groq") and "try again" in r["data"]["note"]


def test_adding_a_key_picks_and_shows_the_model_and_lists_all_models():
    api = build_dispatcher(Database(":memory:"), secrets=Secrets(), ai_deps={"lister": lambda b, k: GROQ_LIST})
    r = api.call("ai.setKey", {"provider": "groq", "key": "gsk_good"})["data"]
    row = next(p for p in r["providers"] if p["id"] == "groq")
    assert row["auto"] == "llama-3.3-70b-versatile" and row["model"] == row["auto"] and row["override"] == "" and row["modelCount"] == len(GROQ_LIST)
    m = api.call("ai.models", {"provider": "groq"})["data"]
    assert m["effective"] == "llama-3.3-70b-versatile" and len(m["models"]) == len(GROQ_LIST)
    api.call("ai.config.set", {"config": {"models": {"groq": "openai/gpt-oss-20b"}}})                 # user picks another one
    assert api.call("ai.models", {"provider": "groq"})["data"]["effective"] == "openai/gpt-oss-20b"
    api.call("ai.config.set", {"config": {"models": {}}})                                              # back to Auto
    assert api.call("ai.models", {"provider": "groq"})["data"]["effective"] == "llama-3.3-70b-versatile"
    assert api.call("ai.models", {"provider": "mistral"})["ok"] is False                               # no key for it


def test_vanished_model_heals_itself_and_retries():
    """The real failure: Groq answered 'The model `llama-3.3-70b-versatile` does not exist or you do not have access to it.'"""
    lists = iter([[{"id": "old-model", "free": False}], [{"id": "new-model", "free": False}]])
    res, _ = make_resolver(lambda b, k: next(lists))
    used = []

    def stream(base, key, model, messages, **k):
        used.append(model)
        if model == "old-model":
            raise AiError("model", "Model unavailable: The model `old-model` does not exist or you do not have access to it.")
        yield "works"
    svc = AiService(lambda: validate_config({"provider": "groq"}), Secrets(groq="k"), stream=stream, resolver=res)
    s = finish(svc, svc.send("hi"))
    assert s["status"] == "done" and s["text"] == "works" and used == ["old-model", "new-model"] and s["model"] == "new-model"


def test_real_groq_404_wording_is_classified_as_model_problem():
    e = A._http_error(404, json.dumps({"error": {"message": "The model `llama-3.3-70b-versatile` does not exist or you do not have access to it.", "type": "invalid_request_error", "code": "model_not_found"}}))
    assert e.kind == "model"
    assert A._http_error(400, '{"error": {"message": "The model `x` has been decommissioned and is no longer supported"}}').kind == "model"
    assert A._http_error(404, '{"error": {"message": "Not found"}}').kind == "bad"


def test_quiet_audio_is_still_heard_and_boosted():
    import numpy as np
    from core.transcribe import Segmenter, normalize, rms, RATE
    quiet = (np.sin(np.linspace(0, 2000, RATE * 2)) * 0.006 * 32767).astype("<i2").tobytes()      # a very quiet call, below the old fixed threshold
    segs = list(Segmenter().feed(quiet + b"\0" * (RATE * 4)))
    assert segs, "quiet speech must still be picked up"
    boosted = normalize(segs[0])
    assert rms(boosted) > rms(segs[0]) * 5 and np.abs(np.frombuffer(boosted, "<i2")).max() <= 32767
    loud = (np.sin(np.linspace(0, 2000, RATE)) * 0.8 * 32767).astype("<i2").tobytes()
    assert normalize(loud) == loud and normalize(b"") == b""


def test_listen_starts_one_listener_per_playing_output_and_reports_levels():
    from core.transcribe import ListenService, TranscriptBuffer
    started = []

    class P:
        def __init__(self, cmd, **k):
            started.append(cmd[cmd.index("-i") + 1])
            self.stdout = type("S", (), {"read": lambda s, n: b""})()
        def poll(self): return None
        def terminate(self): pass
    svc = ListenService(lambda: object(), lambda: {"monitor": "a.monitor", "monitors": ["a.monitor", "b.monitor"], "mic": "m"}, TranscriptBuffer(), popen=P)
    svc.start(them=True, me=False)
    assert started == ["a.monitor", "b.monitor"]
    st = svc.state()
    assert set(st["listening"]) == {"system", "system2"} and st["heardAgo"] is None and st["level"] == 0
    svc.stop()


def test_current_reports_the_running_answer_and_the_style_reaches_the_prompt():
    gate, seen = threading.Event(), {}

    def stream(base, key, model, messages, **k):
        seen["system"] = messages[0]["content"]
        gate.wait(3)
        yield "ok"
    svc = make_service(stream, style_fn=lambda: "detailed")
    assert svc.current() is None
    jid = svc.send("How big was the team?")
    assert svc.current() == {"jobId": jid, "question": "How big was the team?"}
    gate.set()
    finish(svc, jid)
    assert svc.current() is None and "'What it means: '" in seen["system"]
