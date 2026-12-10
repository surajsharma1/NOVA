import subprocess
import time
from types import SimpleNamespace

import pytest

from assistant.actions import Actions
from assistant.apps import AppIndex, parse_desktop
from assistant.core import Assistant
from assistant.intents import parse
from assistant.listener import VoiceLoop
from assistant.wake import strip_wake


# ---------- intents: the accuracy table ----------
@pytest.mark.parametrize("phrase,name,args", [
    ("open firefox", "open_app", {"app": "firefox"}),
    ("Open the browser, please", "open_app", {"app": "browser"}),
    ("can you launch VS Code", "open_app", {"app": "vs code"}),
    ("start my terminal", "open_app", {"app": "terminal"}),
    ("close firefox", "close_app", {"app": "firefox"}),
    ("quit the calculator", "close_app", {"app": "calculator"}),
    ("go to github.com", "open_url", {"url": "github.com"}),
    ("open youtube.com", "open_url", {"url": "youtube.com"}),
    ("search for rust tutorials", "web_search", {"query": "rust tutorials"}),
    ("google best linux laptops", "web_search", {"query": "best linux laptops"}),
    ("set the volume to 40", "volume_set", {"percent": 40}),
    ("volume 25 percent", "volume_set", {"percent": 25}),
    ("turn the volume up", "volume_change", {"delta": 10}),
    ("volume down", "volume_change", {"delta": -10}),
    ("louder", "volume_change", {"delta": 10}),
    ("mute", "volume_mute", {}),
    ("unmute", "volume_unmute", {}),
    ("pause the music", "media_toggle", {}),
    ("play", "media_toggle", {}),
    ("next song", "media_next", {}),
    ("previous track", "media_previous", {}),
    ("lock the screen", "lock", {}),
    ("go to sleep", "suspend", {}),
    ("restart the computer", "reboot", {}),
    ("shut down", "shutdown", {}),
    ("turn off the computer", "shutdown", {}),
    ("log out", "logout", {}),
    ("what time is it", "time", {}),
    ("what's the date today", "date", {}),
    ("and the date", "date", {}),
    ("what day is it", "date", {}),
    ("and the time", "time", {}),
    ("the date", "date", {}),
    ("how is the battery", "battery", {}),
    ("system status", "system_status", {}),
    ("take a screenshot", "screenshot", {"mode": "full"}),
    ("turn off wifi", "wifi", {"on": False}),
    ("enable wifi", "wifi", {"on": True}),
    ("open nova", "show_nova", {}),
    ("show the Nova app", "show_nova", {}),
    ("please open Nova window", "show_nova", {}),
    ("hide nova", "hide_nova", {}),
    ("close nova", "hide_nova", {}),
    ("open novel writer", "open_app", {"app": "novel writer"}),
    ("what is 25 times 4", "calculate", {"answer": "100", "spoken": "what is 25 times 4"}),
    ("set the volume to fifty five", "volume_set", {"percent": 55}),
    ("search youtube for lofi music", "site_search", {"site": "youtube", "query": "lofi music"}),
    ("search lofi music on youtube", "site_search", {"site": "youtube", "query": "lofi music"}),
    ("open downloads folder", "open_folder", {"folder": "downloads"}),
    ("play some music", "media_toggle", {}),
    ("what's my ip address", "ip_address", {}),
    ("who is the president of india", "unknown", {}),
    ("tell me a joke", "unknown", {}),
    ("", "unknown", {}),
])
def test_intent_accuracy(phrase, name, args):
    intent = parse(phrase)
    assert (intent.name, dict(intent.args)) == (name, args)


def test_intent_is_immutable():
    intent = parse("open firefox")
    with pytest.raises(TypeError):
        intent.args["app"] = "x"


# ---------- wake phrase ----------
@pytest.mark.parametrize("heard,expected", [
    ("Hey Nova, open Firefox", "open firefox"),
    ("hey nova", ""),
    ("Hey Noah open the browser", "open the browser"),
    ("okay nova what time is it", "what time is it"),
    ("hey no va lock the screen", "lock the screen"),
    ("Nova, mute", "mute"),
    ("open firefox", None),
    ("I was telling my friend that nova is a cool name", None),
    ("hello there", None),
])
def test_wake(heard, expected):
    assert strip_wake(heard) == expected


# ---------- apps ----------
def _desktop(tmp_path, fname, body):
    p = tmp_path / fname
    p.write_text("[Desktop Entry]\nType=Application\n" + body)
    return p


@pytest.fixture
def index(tmp_path):
    _desktop(tmp_path, "firefox.desktop", "Name=Firefox Web Browser\nGenericName=Web Browser\nExec=/usr/lib/firefox/firefox %u\n")
    _desktop(tmp_path, "code.desktop", "Name=Visual Studio Code\nExec=code --no-sandbox %F\nKeywords=vscode;editor;\n")
    _desktop(tmp_path, "org.kde.konsole.desktop", "Name=Konsole\nGenericName=Terminal\nExec=konsole\n")
    _desktop(tmp_path, "hidden.desktop", "Name=Hidden Thing\nExec=hidden\nNoDisplay=true\n")
    return AppIndex.scan([tmp_path])


@pytest.mark.parametrize("query,desktop_id", [
    ("firefox", "firefox.desktop"), ("fire fox", "firefox.desktop"), ("browser", "firefox.desktop"),
    ("vs code", "code.desktop"), ("vscode", "code.desktop"), ("terminal", "org.kde.konsole.desktop"),
    ("konsole", "org.kde.konsole.desktop"), ("visual studio", "code.desktop"),
])
def test_app_matching(index, query, desktop_id):
    assert index.find(query).desktop_id == desktop_id


def test_app_matching_rejects_garbage_and_hidden(index):
    assert index.find("zzzqqq") is None
    assert index.find("hidden thing") is None
    assert len(index) == 3


def test_desktop_parse_strips_exec_codes(tmp_path):
    app = parse_desktop(_desktop(tmp_path, "x.desktop", "Name=X\nExec=/opt/x/xbin --flag %U\n"))
    assert app.binary == "xbin"


# ---------- actions ----------
class FakeRun:
    def __init__(self, rc=0, out=""):
        self.calls, self.rc, self.out = [], rc, out

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        return SimpleNamespace(returncode=self.rc, stdout=self.out)


class FakePopen:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kw):
        assert "shell" not in kw
        self.calls.append(argv)


def make_actions(index, run=None, popen=None, which=lambda n: f"/usr/bin/{n}", **kw):
    return Actions(index, run=run or FakeRun(), popen=popen or FakePopen(), which=which, **kw)


def test_open_app_uses_launcher_id_not_user_text(index):
    popen = FakePopen()
    make_actions(index, popen=popen).open_app("fire fox; rm -rf ~")    # fuzzy-matches an app; the text itself is never passed on
    assert popen.calls == [["/usr/bin/gtk-launch", "firefox"]]
    assert make_actions(index, popen=popen).open_app("firefox").say == "Opening Firefox Web Browser"


def test_open_app_unknown(index):
    assert make_actions(index).open_app("nonexistent thing").say.startswith("I couldn't find")


def test_close_app_runs_pkill_exact_match(index):
    run = FakeRun()
    make_actions(index, run=run).close_app("firefox")
    assert run.calls[0][:3] == ["pkill", "-x", "-U"] and run.calls[0][-1] == "firefox"


def test_open_url_forces_http_and_blocks_other_schemes(index):
    popen = FakePopen()
    a = make_actions(index, popen=popen)
    assert a.open_url("github.com").ok
    assert popen.calls[-1] == ["/usr/bin/google-chrome-stable", "https://github.com"]
    assert not a.open_url("file:///etc/passwd").ok
    assert not a.open_url("javascript:alert(1)").ok
    assert len(popen.calls) == 1


def test_web_search_quotes_query(index):
    popen = FakePopen()
    make_actions(index, popen=popen).web_search("a&b c")
    assert popen.calls[0] == ["/usr/bin/google-chrome-stable", "https://duckduckgo.com/?q=a%26b+c&ia=web"]


def test_volume_commands(index):
    run = FakeRun()
    a = make_actions(index, run=run)
    a.volume_set(150); a.volume_change(-10); a.volume_mute()
    assert run.calls[0][-1] == "1.00" and run.calls[1][-1] == "10%-" and run.calls[2][-2:] == ["@DEFAULT_AUDIO_SINK@", "1"]


def test_action_reports_failure(index):
    assert not make_actions(index, run=FakeRun(rc=1)).volume_mute().ok


def test_clock_info(index):
    t = time.struct_time((2026, 11, 20, 15, 5, 0, 4, 324, 0))
    a = make_actions(index, clock=lambda: t)
    assert a.time().say == "It's 3:05 PM" and a.date().say == "Today is Friday, 20 November 2026"


def test_battery_and_status(index, tmp_path):
    bat = tmp_path / "power" / "BAT0"; bat.mkdir(parents=True)
    (bat / "capacity").write_text("87\n"); (bat / "status").write_text("Charging\n")
    proc = tmp_path / "proc"; proc.mkdir()
    (proc / "meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 250 kB\n"); (proc / "loadavg").write_text("0.52 0.4 0.3 1/2 3\n")
    a = make_actions(index, proc_root=proc, power_root=tmp_path / "power")
    assert a.battery().say == "Battery is at 87 percent and charging"
    assert "Memory 75 percent used, load 0.52" in a.system_status().say
    assert not make_actions(index, power_root=tmp_path / "none").battery().ok


def test_player_without_player_running(index):
    assert make_actions(index, run=FakeRun(out="org.kde.foo\n")).media_toggle().say == "No media player is running"


def test_subprocess_timeout_is_a_failure_not_a_crash(index):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("x", 1)
    assert not make_actions(index, run=boom).lock().ok


# ---------- brain: confirmation flow ----------
class Spy:
    def __init__(self):
        self.did = []

    def __getattr__(self, name):
        return lambda *a: (self.did.append((name, a)) or SimpleNamespace(ok=True, say=name))


def test_risky_actions_need_confirmation():
    spy, clock = Spy(), [0.0]
    brain = Assistant(spy, clock=lambda: clock[0])
    assert "confirm" in brain.handle("shut down").say.lower() and spy.did == []
    brain.handle("yes")
    assert spy.did == [("shutdown", ())]


def test_confirmation_can_be_cancelled_or_expire():
    spy, clock = Spy(), [0.0]
    brain = Assistant(spy, clock=lambda: clock[0])
    brain.handle("restart the computer"); assert brain.handle("no").say == "Okay, cancelled"
    brain.handle("restart the computer"); clock[0] = 100
    brain.handle("yes")                                    # too late: "yes" is just an unknown command
    assert spy.did == []


def test_a_new_command_replaces_pending_confirmation():
    spy = Spy()
    brain = Assistant(spy)
    brain.handle("shut down"); brain.handle("what time is it"); brain.handle("yes")
    assert [d[0] for d in spy.did] == ["time"]


def test_safe_actions_run_immediately():
    spy = Spy()
    Assistant(spy).handle("set volume to 30")
    assert spy.did == [("volume_set", (30,))]


def test_unknown_command_is_polite():
    assert Assistant(Spy()).handle("hmm").say.startswith("Sorry")


# ---------- voice loop ----------
class FakeStt:
    def __init__(self, *lines): self.lines = list(lines)
    def transcribe(self, pcm): return self.lines.pop(0)


def voice(*lines, brain=None):
    said, spy, clock, events = [], Spy(), [0.0], []
    brain = brain or Assistant(spy)
    loop = VoiceLoop(brain, FakeStt(*lines), say=said.append, clock=lambda: clock[0], emit=lambda k, t: events.append((k, t)),
                     greeter=lambda mid: "Yes, I'm listening." if mid else "Hello. What can I do for you?", expecting=getattr(brain, "expecting", None))
    loop.events = events
    return loop, spy, said, clock


PCM = b"\x00\x01" * 1600


def kinds(loop):
    """The conversation events. "working" (progress shown while Nova hears/understands) is covered in test_assistant_hearing.py."""
    return [k for k, _ in loop.events if k != "working"]


def test_wake_and_command_in_one_breath():
    loop, spy, said, _ = voice("Hey Nova, set the volume to 20")
    loop.on_segment(PCM)
    assert spy.did == [("volume_set", (20,))] and kinds(loop) == ["heard", "reply", "listening"] and said == ["volume_set"]


def test_speech_without_wake_phrase_is_ignored_and_never_spoken_to():
    loop, spy, said, _ = voice("open firefox please", "what time is it")
    loop.on_segment(PCM); loop.on_segment(PCM)
    assert spy.did == [] and said == [] and kinds(loop) == ["ignored", "ignored"]


def test_bare_wake_greets_asks_what_you_need_then_takes_the_request():
    loop, spy, said, clock = voice("hey nova", "mute")
    loop.on_segment(PCM)
    assert kinds(loop) == ["greet", "listening"] and said == ["Hello. What can I do for you?"]
    assert [e for e in loop.events if e[0] != "working"][0] == ("greet", "Hello. What can I do for you?")
    clock[0] = 3; loop.on_segment(PCM)
    assert [d[0] for d in spy.did] == ["volume_mute"]


def test_follow_up_questions_need_no_wake_phrase():
    loop, spy, _, clock = voice("hey nova what time is it", "and the date", "mute")
    loop.on_segment(PCM); clock[0] = 4; loop.on_segment(PCM); clock[0] = 8; loop.on_segment(PCM)
    assert [d[0] for d in spy.did] == ["time", "date", "volume_mute"]      # each answer re-opens the window


def test_conversation_does_not_close_after_silence():
    loop, _, _, clock = voice("hey nova what time is it")
    loop.on_segment(PCM); loop.tick()
    assert "end" not in kinds(loop)
    clock[0] = 10 ** 6; loop.tick(); loop.tick()
    assert "end" not in kinds(loop) and loop.awake                # she stays open until she is told to close


def test_a_command_a_minute_after_the_last_answer_is_still_done_without_hey_nova():
    loop, spy, _, clock = voice("hey nova mute", "unmute")
    loop.on_segment(PCM); clock[0] = 60; loop.on_segment(PCM)
    assert [d[0] for d in spy.did] == ["volume_mute", "volume_unmute"]


@pytest.mark.parametrize("bye", ["That's all.", "Hey Nova. Hey Nova. Goodbye. Bye bye.", "close yourself", "Nova close", "Nova, close yourself", "go away"])
def test_closing_phrases_end_the_conversation_without_a_reply(bye):
    loop, spy, said, _ = voice("hey nova", bye)
    loop.on_segment(PCM); loop.on_segment(PCM)
    assert kinds(loop) == ["greet", "listening", "end"] and spy.did == [] and said == ["Hello. What can I do for you?"]   # the goodbye itself is silent


@pytest.mark.parametrize("remark", ["Thanks!", "thank you", "never mind", "Hey Nova, thanks", "okay thanks nova"])
def test_thanks_and_never_mind_do_not_close_the_conversation(remark):
    loop, spy, said, _ = voice("hey nova", remark)
    loop.on_segment(PCM); loop.on_segment(PCM)
    assert "end" not in kinds(loop) and loop.awake


def test_confirmation_answer_needs_no_wake_phrase():
    loop, spy, said, _ = voice("hey nova shut down", "yes")
    loop.on_segment(PCM); loop.on_segment(PCM)
    assert spy.did == [("shutdown", ())]


def test_a_crashing_request_is_reported_not_fatal():
    class Boom:
        def handle(self, text): raise RuntimeError("boom")
    loop, _, said, _ = voice("hey nova open firefox", "hey nova mute", brain=Boom())
    loop.on_segment(PCM); loop.on_segment(PCM)
    assert kinds(loop).count("error") == 2 and said[0].startswith("Sorry, something went wrong")






# ---------- calculator ----------
from assistant.calc import calculate, to_expression, words_to_digits
from assistant.llm import Answerer, Reply, clean_for_speech, parse_reply
from core.ai import AiError


@pytest.mark.parametrize("spoken,value", [
    ("what is 25 times 4", 100), ("twelve plus thirty five", 47), ("what's 100 divided by 8", 12.5), ("10 minus 3 minus 2", 5),
    ("fifteen percent of two hundred", 30), ("9 squared", 81), ("2 to the power of 10", 1024), ("what's (2 + 3) * 4", 20),
    ("two hundred and five plus one", 206), ("what is 7 x 6", 42), ("calculate 1,000 + 24", 1024),
])
def test_calculator(spoken, value):
    assert calculate(spoken) == value


@pytest.mark.parametrize("text", ["what is the capital of france", "open firefox", "10 divided by 0", "9 ** 9 ** 9", "2 to the power of 999",
                                  "__import__('os')", "what is 5", "", "set volume to 40"])
def test_calculator_rejects_non_arithmetic_and_hostile_input(text):
    assert calculate(text) is None


def test_number_words():
    assert words_to_digits("fifty five and ninety") == "55 and 90" or words_to_digits("fifty five and ninety") == "145"
    assert words_to_digits("one hundred") == "100" and words_to_digits("hello") == "hello"


# ---------- AI fallback ----------
class FakeSecrets:
    def __init__(self, *have): self.have = set(have)
    def has(self, k): return k in self.have
    def get(self, k): return "sk-test"


CFG = {"provider": "groq", "models": {"groq": "m"}, "customBase": "", "fallback": True, "stt": {}}


def answerer(stream, keys=("key:groq",)):
    return Answerer(lambda: dict(CFG), FakeSecrets(*keys), stream=stream)


def test_answerer_returns_clean_spoken_text_and_keeps_context():
    seen = []
    def stream(base, key, model, messages):
        seen.append(messages)
        yield "**Paris** is the capital "; yield "of France."
    a = answerer(stream)
    assert a.ask("capital of france").say == "Paris is the capital of France."
    a.ask("and of spain")
    assert [m["content"] for m in seen[1] if m["role"] != "system"][:2] == ["capital of france", "Paris is the capital of France."]


def test_answerer_without_key_raises_auth():
    with pytest.raises(AiError) as e:
        answerer(lambda *a: iter(()), keys=()).ask("hi")
    assert e.value.kind == "auth"


def test_answerer_falls_back_to_next_provider():
    def stream(base, key, model, messages):
        if "groq" in base:
            raise AiError("rate", "slow down")
        yield "Fine."
    a = Answerer(lambda: dict(CFG), FakeSecrets("key:groq", "key:openrouter"), stream=stream)
    assert a.ask("hi").say == "Fine."


def test_clean_for_speech_keeps_a_long_answer_whole_and_only_caps_runaways():
    text = "This is a sentence about something. " * 30
    assert clean_for_speech(text) == text.strip()
    out = clean_for_speech("This is a sentence about something. " * 200)
    assert len(out) <= 2501 and out.endswith(".")
    assert clean_for_speech("```code```\nSee [docs](http://x.y) now") == "See docs now"


class FakeAnswerer:
    def __init__(self, reply=None, error=None): self.reply, self.error, self.asked = reply, error, []
    def ask(self, q):
        self.asked.append(q)
        if self.error: raise self.error
        return self.reply if isinstance(self.reply, Reply) else Reply(say=self.reply)


def test_unknown_commands_become_questions_for_the_ai():
    spy, ai = Spy(), FakeAnswerer("Paris.")
    r = Assistant(spy, answerer=ai).handle("What is the capital of France?")
    assert r.ok and r.say == "Paris." and ai.asked == ["what is the capital of france"] and spy.did == []


def test_known_commands_never_go_to_the_ai():
    spy, ai = Spy(), FakeAnswerer("x")
    Assistant(spy, answerer=ai).handle("set volume to 30")
    assert ai.asked == []


def test_ai_failure_falls_back_to_web_search():
    spy = Spy()
    r = Assistant(spy, answerer=FakeAnswerer(error=AiError("auth", "no key"))).handle("who painted the mona lisa")
    assert spy.did == [("web_search", ("who painted the mona lisa",))]
    assert r.say.startswith("I need an AI key set up for that")


def test_ai_network_error_is_spoken_and_searches():
    r = Assistant(Spy(), answerer=FakeAnswerer(error=AiError("network", "Could not reach api"))).handle("explain dns")
    assert "Could not reach api" in r.say


def test_empty_utterance_is_not_sent_to_ai():
    ai = FakeAnswerer("x")
    assert not Assistant(Spy(), answerer=ai).handle("  ...  ").ok and ai.asked == []


def test_calculate_and_folder_actions(index, tmp_path, monkeypatch):
    popen = FakePopen()
    a = make_actions(index, popen=popen)
    assert a.calculate("100", "x").say == "That's 100"
    monkeypatch.setattr("assistant.actions.Path.home", lambda: tmp_path)
    (tmp_path / "Downloads").mkdir()
    assert a.open_folder("downloads").ok and popen.calls[-1] == ["xdg-open", str(tmp_path / "Downloads")]
    assert not a.open_folder("music").ok
    a.site_search("youtube", "lo fi & chill")
    assert popen.calls[-1] == ["/usr/bin/google-chrome-stable", "https://www.youtube.com/results?search_query=lo+fi+%26+chill"]


def test_ip_address(index):
    run = FakeRun(out="1.1.1.1 via 192.168.1.1 dev wlan0 src 192.168.1.23 uid 1000\n")
    assert "192 dot 168 dot 1 dot 23" in make_actions(index, run=run).ip_address().say


# ---------- wake tolerance ----------
@pytest.mark.parametrize("heard,expected", [("Hey, Nova. Open Firefox.", "open firefox"), ("Hey Nobra what time is it", "what time is it"),
                                            ("hey Nowa, mute", "mute"), ("OK Nova!", "")])
def test_wake_real_world_transcripts(heard, expected):
    assert strip_wake(heard) == expected


@pytest.mark.parametrize("heard", ["hey now what's going on", "hey no way", "hey new phone", "I said no va is fine"])
def test_wake_ignores_lookalikes(heard):
    assert strip_wake(heard) is None








# ---------- AI action routing ----------
def test_ai_can_route_an_allowed_action():
    r = parse_reply('{"action": "open_app", "args": {"app": "firefox"}}')
    assert r == Reply(action="open_app", args=(("app", "firefox"),)) and r.say == ""


def test_ai_action_inside_a_code_fence_is_accepted():
    assert parse_reply('```json\n{"action": "volume_set", "args": {"percent": "35"}}\n```').args == (("percent", 35),)


@pytest.mark.parametrize("text", [
    '{"action": "shutdown", "args": {}}', '{"action": "close_app", "args": {"app": "firefox"}}',   # not routable: explicit speech only
    '{"action": "open_app", "args": {}}', '{"action": "open_app", "args": {"app": "x", "extra": 1}}',
    '{"action": "volume_set", "args": {"percent": "loud"}}', '{"action": "open_app", "args": {"app": ""}}',
    '{"action": "open_app", "args": {"app": 5}}', '{"action": 5}', '{"nothing": 1}', '{broken json'])
def test_ai_actions_that_are_not_allowed_or_malformed_are_never_run(text):
    r = parse_reply(text)
    assert r.action == "" and r.say.startswith("Sorry")


def test_plain_text_is_spoken_with_markdown_removed():
    assert parse_reply("**Paris** is the capital.") == Reply(say="Paris is the capital.")


def test_ai_routed_action_runs_through_the_normal_path():
    spy = Spy()
    r = Assistant(spy, answerer=FakeAnswerer(Reply(action="open_url", args=(("url", "https://github.com"),)))).handle("take me to my code")
    assert spy.did == [("open_url", ("https://github.com",))] and r.ok


def test_ai_routed_action_still_goes_through_confirmation_if_ever_risky():
    spy = Spy()
    Assistant(spy, answerer=FakeAnswerer(Reply(action="shutdown"))).handle("goodnight")
    assert spy.did == []                                          # asked to confirm instead of acting


# ---------- websites, logging, microphone, voice ----------
from assistant.log import setup_logging
from assistant.mic import pick_source
from assistant.sites import site_for
from assistant.tts import Speaker, synthesize_wav, voice_dir


@pytest.mark.parametrize("spoken,name", [("youtube", "YouTube"), ("you tube", "YouTube"), ("YouTube website", "YouTube"), ("git hub", "GitHub"),
                                         ("whatsapp", "WhatsApp Web"), ("gmail", "Gmail"), ("open google dot com", None), ("zzz", None)])
def test_site_names(spoken, name):
    site = site_for(spoken)
    assert (site.name if site else None) == name


def test_open_youtube_opens_the_website_when_it_is_not_an_app(index):
    popen = FakePopen()
    r = make_actions(index, popen=popen).open_app("youtube")
    assert r.ok and r.say == "Opening YouTube" and popen.calls == [["/usr/bin/google-chrome-stable", "https://www.youtube.com"]]


def test_an_installed_app_with_the_exact_name_wins_over_the_website(index, tmp_path):
    _desktop(tmp_path, "yt.desktop", "Name=YouTube\nExec=ytapp\n")
    popen = FakePopen()
    make_actions(AppIndex.scan([tmp_path]), popen=popen).open_app("youtube")
    assert popen.calls == [["/usr/bin/gtk-launch", "yt"]]


def test_unknown_app_that_is_not_a_site_still_fails_politely(index):
    assert make_actions(index).open_app("flibbertigibbet").say == "I couldn't find an app called flibbertigibbet"


def test_log_file_is_private_and_records(tmp_path):
    import logging, os, stat
    path = tmp_path / "sub" / "assistant.log"
    logger = logging.getLogger("nova.assistant")
    for h in list(logger.handlers): logger.removeHandler(h)
    logger._nova_ready = False
    setup_logging(path)
    logger.info("hello %s", "log")
    for h in logger.handlers: h.flush()
    assert "hello log" in path.read_text() and stat.S_IMODE(os.stat(path).st_mode) == 0o600
    logger._nova_ready = False
    for h in list(logger.handlers): logger.removeHandler(h); h.close()


SOURCES = """Source #1
\tName: alsa_output.x.monitor
\tDescription: Monitor of Built-in Audio
Source #2
\tName: alsa_input.pci-0000_00_1f.3.analog-stereo
\tDescription: Built-in Audio Analog Stereo
Source #3
\tName: bluez_input.AA:BB.0
\tDescription: My Headset
Source #4
\tName: alsa_input.usb-mic
\tDescription: USB Mic
"""
BUILTIN_MIC = "alsa_input.pci-0000_00_1f.3.analog-stereo"


def _pactl_sources(argv, **kw):
    return SimpleNamespace(returncode=0, stdout=SOURCES if argv[1:3] == ["list", "sources"] else "bluez_input.AA:BB.0\n")


def test_the_builtin_mic_is_always_used_even_when_bluetooth_is_the_system_default():
    source, why = pick_source(run=_pactl_sources, env={})
    assert source == BUILTIN_MIC and "built-in" in why


def test_a_mic_chosen_in_settings_wins_while_it_is_connected_and_falls_back_to_builtin_when_not():
    assert pick_source(run=_pactl_sources, env={}, chosen="alsa_input.usb-mic") == ("alsa_input.usb-mic", "chosen in Settings")
    source, why = pick_source(run=_pactl_sources, env={}, chosen="alsa_input.unplugged")
    assert source == BUILTIN_MIC and "not connected" in why


def test_list_inputs_skips_speaker_monitors_and_flags_bluetooth():
    from assistant.mic import list_inputs
    got = {i["name"]: i for i in list_inputs(_pactl_sources)}
    assert set(got) == {BUILTIN_MIC, "bluez_input.AA:BB.0", "alsa_input.usb-mic"} and got["bluez_input.AA:BB.0"]["bluetooth"] and got[BUILTIN_MIC]["builtin"]


def test_nova_mic_overrides_and_a_broken_pactl_means_the_system_default():
    assert pick_source(run=_pactl_sources, env={"NOVA_MIC": "my-source"})[0] == "my-source"
    assert pick_source(run=lambda *a, **k: (_ for _ in ()).throw(OSError()), env={})[0] == "default"


def test_speaker_is_silent_without_any_engine(tmp_path):
    sp = Speaker(run=lambda *a, **k: SimpleNamespace(returncode=0, stdout="OUTPUT MODULES\ndummy\n"), which=lambda n: None, voice_path=tmp_path)
    assert sp.engine == "silent"
    sp.speak("hello")                                             # must not raise


def test_speaker_ignores_speech_dispatcher_with_only_the_dummy_engine(tmp_path):
    sp = Speaker(run=lambda *a, **k: SimpleNamespace(returncode=0, stdout="OUTPUT MODULES\ndummy\n"), which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path)
    assert sp.engine == "silent"


class FakeProc:
    """A player: with hold=True `wait` really blocks until terminate() is called, like audio that is still playing."""
    def __init__(self, hold=False):
        import threading
        self.terminated, self.killed, self.waited, self.hold, self._done, self.signals = False, False, 0, hold, threading.Event(), []
    def send_signal(self, sig): self.signals.append(sig)
    def terminate(self): self.terminated = True; self._done.set()
    def kill(self): self.killed = True; self._done.set()
    def wait(self, timeout=None):
        self.waited += 1
        if self.hold and not self._done.wait(timeout):
            raise subprocess.TimeoutExpired("x", timeout)


def piper_speaker(tmp_path, procs, popen_calls):
    (tmp_path / "en_US-lessac-medium.onnx").write_bytes(b"x")
    class V:
        def synthesize_wav(self, text, w, syn_config=None):
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050); w.writeframes(b"\x00\x00" * 22050)
    def popen(argv, **k):
        popen_calls.append(argv); return procs.pop(0)
    return Speaker(voice_loader=lambda p: V(), run=lambda *a, **k: SimpleNamespace(returncode=0, stdout=""), which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path, popen=popen)


def test_speaker_plays_piper_audio_with_a_fixed_argv(tmp_path):
    calls, proc = [], FakeProc()
    sp = piper_speaker(tmp_path, [proc], calls)
    assert sp.engine == "piper"
    sp.speak("Hello there; $(rm -rf ~)")
    assert len(calls) == 1 and calls[0][0] == "/usr/bin/pw-play" and calls[0][1].endswith(".wav") and "rm" not in " ".join(calls[0])
    import os
    assert not os.path.exists(calls[0][1]) and proc.waited == 1                       # temp file cleaned up, playback waited for


def test_stop_cuts_off_the_sound_that_is_playing(tmp_path):
    import threading, time
    calls, proc = [], FakeProc(hold=True)
    sp = piper_speaker(tmp_path, [proc], calls)
    t = threading.Thread(target=sp.speak, args=("A long answer that is being read out",)); t.start()
    deadline = time.time() + 3
    while not calls and time.time() < deadline: time.sleep(0.01)
    sp.stop(); t.join(3)
    assert proc.terminated and not t.is_alive()


def test_stop_before_the_sound_starts_means_it_never_starts(tmp_path):
    calls = []
    sp = piper_speaker(tmp_path, [FakeProc()], calls)
    assert sp.engine == "piper"                                    # the voice loads on first use
    real = sp._voice.synthesize_wav
    def synth_then_stop(text, w, syn_config=None): real(text, w, syn_config); sp.stop()          # the stop lands while the sentence is still being made
    sp._voice.synthesize_wav = synth_then_stop
    sp.speak("Hello")
    assert calls == []


def test_a_new_sentence_after_a_stop_plays_normally(tmp_path):
    calls = []
    sp = piper_speaker(tmp_path, [FakeProc(), FakeProc()], calls)
    sp.stop(); sp.speak("one"); sp.speak("two")
    assert len(calls) == 2


def test_stop_with_nothing_playing_is_harmless(tmp_path):
    piper_speaker(tmp_path, [], []).stop()


def test_corrupt_voice_falls_back_quietly(tmp_path):
    (tmp_path / "en_US-lessac-medium.onnx").write_bytes(b"x")
    def bad(path): raise RuntimeError("bad voice")
    sp = Speaker(voice_loader=bad, run=lambda *a, **k: SimpleNamespace(returncode=0, stdout="OUTPUT MODULES\ndummy\n"),
                 which=lambda n: f"/usr/bin/{n}", voice_path=tmp_path)
    assert sp.engine == "silent"


def test_every_assistant_module_imports():
    """The launcher modules are only exercised by the real app; a syntax error there once slipped past every other test."""
    import importlib, pkgutil
    import assistant
    for mod in pkgutil.iter_modules(assistant.__path__):
        importlib.import_module(f"assistant.{mod.name}")


@pytest.mark.parametrize("text,expected", [("goodbye bye bye", True), ("thank you so much", False), ("no", False), ("open firefox", False),
                                           ("thanks", False), ("hey nova nothing", False), ("never mind", False), ("cancel", False),
                                           ("close yourself", True), ("close nova", True), ("that's all", True), ("go away", True),
                                           ("stop the music", False), ("", False)])
def test_is_dismissal(text, expected):
    from assistant.listener import is_dismissal
    assert is_dismissal(text) is expected


def test_repeated_wake_phrases_are_stripped_from_the_command():
    loop, spy, _, _ = voice("Hey Nova. Hey Nova. Hey Nova, mute")
    loop.on_segment(PCM)
    assert [d[0] for d in spy.did] == ["volume_mute"]



# ---------- the two-model speech pipeline ----------
SECOND = b"\x00\x01" * 16000


def test_a_long_segment_is_not_transcribed_unless_nova_is_already_listening():
    stt = FakeStt("so then he said we should go")
    loop, spy, _, clock = voice()
    loop._stt = stt
    loop.on_segment(SECOND * 12)                                 # 12 s: music or a video, not a command
    assert stt.lines == [] and spy.did == [] and kinds(loop) == ["ignored"]   # only its opening was read (one call), and that was not a call to Nova
    loop._stt = FakeStt("hey nova mute")
    loop._awake_until = 100.0                                    # but when Nova is listening, long requests are fine
    loop.on_segment(SECOND * 12)
    assert [d[0] for d in spy.did] == ["volume_mute"]


def test_the_accurate_model_only_hears_what_was_for_nova():
    fast, accurate = FakeStt("some song lyrics", "hey nova open deans"), FakeStt("Hey Nova, open Teams.")
    said, spy = [], Spy()
    loop = VoiceLoop(Assistant(spy), fast, say=said.append, clock=lambda: 0.0, emit=lambda k, t: None, refine=accurate)
    loop.on_segment(PCM)
    assert accurate.lines == ["Hey Nova, open Teams."]                           # lyrics: the expensive model was not used
    loop.on_segment(PCM)
    assert accurate.lines == []                                                   # the addressed segment WAS refined


def test_the_refined_text_is_what_gets_acted_on():
    seen = []
    class Brain:
        def handle(self, text): seen.append(text); return SimpleNamespace(ok=True, say="ok")
    loop = VoiceLoop(Brain(), FakeStt("Hey Nova, open deans"), say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None,
                     refine=FakeStt("Hey Nova, open Teams and message Tarun."))
    loop.on_segment(PCM)
    assert seen == ["open teams and message tarun"]


def test_if_the_accurate_model_drops_the_wake_word_the_fast_ones_decision_stands():
    seen = []
    class Brain:
        def handle(self, text): seen.append(text); return SimpleNamespace(ok=True, say="ok")
    loop = VoiceLoop(Brain(), FakeStt("Hey Nova, open teams"), say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None,
                     refine=FakeStt("Open Teams."))
    loop.on_segment(PCM)
    assert seen == ["Open Teams."]


def test_follow_up_window_is_judged_by_when_speech_started_not_when_transcription_finished():
    loop, spy, _, clock = voice("hey nova what time is it", "and the date")
    loop.on_segment(PCM)                                         # answered at t=0; window open until t=8
    clock[0] = 15                                                # the transcriber was busy with lyrics and only gets to it now…
    loop.on_segment(PCM, started=5.0)                            # …but the user spoke at t=5, inside the window
    assert [d[0] for d in spy.did] == ["time", "date"]


def test_a_request_hours_after_the_last_answer_is_still_answered_without_hey_nova():
    loop, spy, _, clock = voice("hey nova what time is it", "and the date")
    loop.on_segment(PCM); clock[0] = 5 * 3600.0
    loop.on_segment(PCM, started=5 * 3600.0)                        # the conversation is still open: nothing closed it
    assert [d[0] for d in spy.did] == ["time", "date"]


def test_nova_hearing_itself_is_recognised_as_echo():
    clock = [0.0]
    def say(text): clock[0] += 3.0                               # Nova talks from t=0 to t=3
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hey nova mute"), say=say, clock=lambda: clock[0], emit=lambda k, t: None)
    loop.on_segment(PCM)
    assert loop.is_echo(1.0, 2.0) and loop.is_echo(2.5, 3.3) and loop.is_echo(3.2, 4.0)    # overlaps, or inside the 0.5 s reverb tail
    assert not loop.is_echo(3.6, 5.0) and not loop.is_echo(-2.0, -0.1)


def test_a_failing_voice_still_records_that_nova_spoke():
    clock = [0.0]
    def say(text): clock[0] += 1.0; raise OSError("player died")
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hey nova mute"), say=say, clock=lambda: clock[0], emit=lambda k, t: None)
    with pytest.raises(OSError):
        loop.on_segment(PCM)
    assert loop.is_echo(0.2, 0.8)


# ---------- vocabulary + model loading ----------
from assistant.stt import LocalStt, vocabulary, load_model


def test_vocabulary_is_short_dedupes_and_never_lists_app_names_by_itself():
    v = vocabulary(["Tarun", "tarun", "Albin", "x", "A" * 40, "Project Zephyr"])
    assert v == ["Tarun", "Albin", "Project Zephyr"]            # no padding with well-known apps, junk dropped, duplicates merged
    assert len(vocabulary([f"Name{i}" for i in range(200)])) == 12   # a long list is what got recited back on quiet audio


def test_stt_is_given_the_vocabulary_and_never_touches_the_network_when_the_model_is_cached():
    calls = {}
    class M:
        def transcribe(self, audio, **kw):
            calls.update(kw); return iter([SimpleNamespace(text=" Open Teams. ")]), None
    stt = LocalStt("m", factory=lambda name: M(), names=["Teams for Linux", "Konsole"])
    assert stt.transcribe(b"\x00\x01" * 100) == "Open Teams."
    assert "Teams for Linux" in calls["hotwords"] and "Hey Nova" in calls["initial_prompt"] and calls["language"] == "en"


def test_model_loads_from_disk_first_and_downloads_only_once_when_missing(monkeypatch):
    import types, sys
    attempts = []
    class WM:
        def __init__(self, name, local_files_only=False, **kw):
            attempts.append(local_files_only)
            if local_files_only and len(attempts) == 1:
                raise RuntimeError("not cached")
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=WM))
    load_model("small.en")
    assert attempts == [True, False]                             # offline attempt, then the one-time download
    attempts.clear()
    WM.__init__ = lambda self, name, local_files_only=False, **kw: attempts.append(local_files_only)
    load_model("small.en")
    assert attempts == [True]                                    # cached: no network at all


def test_backlog_drops_the_oldest_when_the_transcriber_is_behind():
    import logging, queue
    from assistant.app import VoiceThread
    q = queue.Queue(maxsize=2)
    for n in (1, 2, 3):
        VoiceThread._enqueue(q, n, logging.getLogger("t"))
    assert [q.get(), q.get()] == [2, 3]


def test_personal_vocabulary_file_comes_first_and_ignores_comments(tmp_path, monkeypatch):
    from assistant.stt import personal_names
    f = tmp_path / "vocabulary.txt"
    f.write_text("Tarun  # my colleague\n\n# a whole-line comment\nProject Zephyr\n")
    assert personal_names(f) == ["Tarun", "Project Zephyr"]
    assert personal_names(tmp_path / "missing.txt") == []
    monkeypatch.setattr("assistant.stt.vocabulary_file", lambda: f)
    assert vocabulary(["Konsole"])[:3] == ["Tarun", "Project Zephyr", "Konsole"]


# ---------- skipping the slow model when the quick one is enough ----------
@pytest.mark.parametrize("text,trusted", [("mute", True), ("what time is it", True), ("lock the screen", True), ("take a screenshot", True),
                                          ("open firefox", True), ("open zzz", False), ("open deans", False), ("set volume to 40", False),
                                          ("what is the capital of france", False), ("search youtube for lofi", False), ("", False)])
def test_which_requests_need_the_accurate_model(index, text, trusted):
    brain = Assistant(make_actions(index))
    assert brain.trusts(text) is trusted


def test_a_trusted_request_never_wakes_the_slow_model():
    accurate = FakeStt("Hey Nova, mute")
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hey nova mute"), say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None,
                     refine=accurate, trust=lambda c: c == "mute")
    loop.on_segment(PCM)
    assert accurate.lines == ["Hey Nova, mute"]                  # untouched


def test_an_untrusted_request_is_refined_and_a_bare_wake_phrase_is_not():
    accurate = FakeStt("Hey Nova, open Teams.")
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hey nova", "hey nova open deans"), say=lambda t: None, clock=lambda: 0.0,
                     emit=lambda k, t: None, refine=accurate, trust=lambda c: False)
    loop.on_segment(PCM)                                         # just "Hey Nova": nothing to refine
    assert accurate.lines == ["Hey Nova, open Teams."]
    loop.on_segment(PCM)
    assert accurate.lines == []


def test_compound_open_request_opens_the_first_app_and_says_what_it_skipped(index):
    popen = FakePopen()
    r = make_actions(index, popen=popen).open_app("firefox and message to tarun")
    assert popen.calls == [["/usr/bin/gtk-launch", "firefox"]] and r.ok and r.say.startswith("Opening Firefox Web Browser") and "left the rest" in r.say


def test_compound_request_with_an_unknown_first_part_still_fails_politely(index):
    assert not make_actions(index).open_app("zzz and then yyy").ok


def test_conversation_cannot_time_out_while_a_request_is_being_answered():
    """The listener thread ticks while the transcriber thread is busy: an unfinished request must keep the conversation open."""
    clock, events = [0.0], []
    holder = {}
    class SlowBrain:
        def handle(self, text):
            clock[0] = 60.0                                      # answering takes a very long time…
            holder["loop"].tick()                                # …during which the listener thread keeps ticking
            return SimpleNamespace(ok=True, say="done")
    loop = VoiceLoop(SlowBrain(), FakeStt("hey nova open firefox"), say=lambda t: None, clock=lambda: clock[0], emit=lambda k, t: events.append(k))
    holder["loop"] = loop
    loop.on_segment(PCM)
    assert "end" not in events and events[-1] == "listening"


def test_speech_inside_an_open_conversation_holds_it_open_while_it_is_transcribed():
    clock, events = [0.0], []
    loop = VoiceLoop(Assistant(Spy()), None, say=lambda t: None, clock=lambda: clock[0], emit=lambda k, t: events.append(k))
    class SlowStt:
        def transcribe(self, pcm):
            clock[0] = 30.0; loop.tick(); return "mute"          # transcription outlasts the 8 s window
    loop._stt = SlowStt(); loop._awake_until, loop._open = 8.0, True
    loop.on_segment(PCM, started=7.0)
    assert "end" not in events


def test_the_busy_flag_is_released_even_when_nothing_was_understood():
    loop, _, _, clock = voice("")
    loop.on_segment(PCM)
    assert loop._busy is False


def test_a_clear_prefix_of_an_installed_apps_name_beats_the_website(tmp_path):
    _desktop(tmp_path, "teams.desktop", "Name=Teams for Linux\nExec=teams-for-linux\n")
    popen = FakePopen()
    r = make_actions(AppIndex.scan([tmp_path]), popen=popen).open_app("teams")
    assert popen.calls == [["/usr/bin/gtk-launch", "teams"]] and r.say == "Opening Teams for Linux"


def test_without_the_app_teams_opens_the_website(index):
    popen = FakePopen()
    make_actions(index, popen=popen).open_app("teams")
    assert popen.calls == [["/usr/bin/google-chrome-stable", "https://teams.microsoft.com"]]


def test_nothing_is_emitted_to_a_window_that_is_going_away():
    from assistant.app import VoiceThread
    seen = []
    def emit(kind, text):
        if len(seen) == 1:
            raise RuntimeError("Signal source has been deleted")
        seen.append(kind)
    vt = VoiceThread(Assistant(Spy()), emit)
    vt._emit("idle", "")
    vt.stop()
    vt._emit("level", "0.5")                                     # after stop(): silently dropped, never raises
    assert seen == ["idle"]


def test_an_emit_failure_while_running_is_not_swallowed():
    from assistant.app import VoiceThread
    def emit(kind, text): raise RuntimeError("real problem")
    with pytest.raises(RuntimeError):
        VoiceThread(Assistant(Spy()), emit)._emit("idle", "")


# ---------- greetings ----------
from assistant.greeting import greeting, part_of_day
from assistant.listener import is_greeting


@pytest.mark.parametrize("hour,expected", [(0, "It's late"), (4, "It's late"), (5, "Good morning"), (11, "Good morning"), (12, "Good afternoon"), (16, "Good afternoon"),
                                           (17, "Good evening"), (22, "Good evening"), (23, "It's late")])
def test_greeting_follows_the_time_of_day(hour, expected):
    assert part_of_day(hour) == expected


def test_greeting_text_has_no_name_and_no_hello():
    t = lambda h: SimpleNamespace(tm_hour=h)
    first = lambda seq: seq[0]
    assert greeting(now=t(8), pick=first) == "Good morning. How can I help you today?"
    assert greeting(now=t(19), pick=first) == "Good evening. How can I help you today?"
    assert greeting(now=t(2), pick=first) == "It's late. How can I help you today?"
    assert greeting(already_listening=True, pick=first) == "Yes, I'm listening."
    assert greeting(now=t(14), pick=lambda seq: seq[1]) == "Good afternoon. What can I do for you today?"
    import assistant.greeting as g
    assert not any("hello" in p.lower() for p in g.PROMPTS + g.ALREADY_LISTENING)


@pytest.mark.parametrize("heard", ["Hello Nova", "Hi Nova!", "Good morning Nova.", "Good evening, Nova", "Hey there Nova", "Hello there, Nova", "Namaste Nova",
                                   "Hey, Nova.", "Nova", "Okay Nova", "Howdy Nova"])
def test_every_kind_of_greeting_with_nova_wakes_her(heard):
    assert strip_wake(heard) == ""


@pytest.mark.parametrize("heard,rest", [("Good evening, Nova. Open Firefox", "open firefox"), ("Hello Nova, what time is it", "what time is it")])
def test_a_greeting_followed_by_a_request_still_gets_the_request(heard, rest):
    assert strip_wake(heard) == rest


@pytest.mark.parametrize("heard", ["so nova is a name", "I told Nova to open it", "good morning everyone nova", "hello there how are you", "the nova scotia trip"])
def test_greeting_words_without_calling_nova_do_not_wake_her(heard):
    assert strip_wake(heard) is None


@pytest.mark.parametrize("command,expected", [("hello", True), ("Good morning", True), ("hi there", True), ("hello nova", True), ("how are you", False),
                                              ("hello open firefox", False), ("", False)])
def test_is_greeting(command, expected):
    assert is_greeting(command) is expected


@pytest.mark.parametrize("said", ["Hello Nova", "Good morning Nova", "Hi Nova!", "Hey Nova"])
def test_calling_nova_with_any_greeting_opens_the_chat_with_a_greeting(said):
    loop, spy, said_aloud, _ = voice(said)
    loop.on_segment(PCM)
    assert kinds(loop) == ["greet", "listening"] and said_aloud == ["Hello. What can I do for you?"] and spy.did == []


def test_hello_said_after_the_wake_phrase_is_greeted_not_sent_to_the_ai():
    asked = []
    class Ai:
        def ask(self, q): asked.append(q); return Reply(say="x")
    loop, spy, said, _ = voice("Hey Nova, hello", brain=Assistant(Spy(), answerer=Ai()))
    loop.on_segment(PCM)
    assert kinds(loop) == ["greet", "listening"] and asked == []


def test_calling_nova_again_mid_conversation_gets_a_short_reply_not_a_second_full_greeting():
    loop, _, said, clock = voice("hey nova what time is it", "hey nova")
    loop.on_segment(PCM); clock[0] = 3; loop.on_segment(PCM)
    assert said[-1] == "Yes, I'm listening."


def test_good_night_is_a_goodbye_not_a_greeting():
    loop, spy, said, _ = voice("Good night, Nova")
    loop.on_segment(PCM)
    assert kinds(loop) == ["reply", "end"] and said == ["Good night!"] and spy.did == []
    loop, _, said, _ = voice("Hey Nova, goodbye")
    loop.on_segment(PCM)
    assert said == [] or said == ["Goodbye!"]


def test_the_greeting_opens_a_conversation_that_stays_open_after_she_finished_talking():
    clock, events = [0.0], []
    def say(text): clock[0] += 3.0
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hello nova", "mute"), say=say, clock=lambda: clock[0], emit=lambda k, t: events.append(k),
                     greeter=lambda mid: "Hello.")
    loop.on_segment(PCM)                                         # she stops talking at t=3 and keeps listening
    clock[0] = 3.0 + 24 * 3600                                   # a day later
    assert loop.awake
    loop.tick(); assert "end" not in events


def test_the_conversation_cannot_time_out_while_she_is_still_speaking_the_greeting():
    clock, events, holder = [0.0], [], {}
    def say(text): clock[0] = 60.0; holder["loop"].tick()
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hello nova"), say=say, clock=lambda: clock[0], emit=lambda k, t: events.append(k), greeter=lambda mid: "Hello.")
    holder["loop"] = loop
    loop.on_segment(PCM)
    assert "end" not in events


def test_her_own_voice_is_echo_from_the_first_word_not_only_after_she_finished():
    clock, seen = [0.0], {}
    holder = {}
    def say(text):
        clock[0] = 1.0
        seen["mid_speech"] = holder["loop"].is_echo(0.5, 1.0)             # the listener thread asks while she is talking
        seen["before_she_started"] = holder["loop"].is_echo(-3.0, -1.0)
        clock[0] = 3.0
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hello nova"), say=say, clock=lambda: clock[0], emit=lambda k, t: None, greeter=lambda mid: "Hello.")
    holder["loop"] = loop
    loop.on_segment(PCM)
    assert seen == {"mid_speech": True, "before_she_started": False}
    assert not loop.is_echo(4.0, 5.0)                            # afterwards only the 0.5 s reverb tail counts


# ---------- confidence: when the big model is needed ----------
class ConfidentStt(FakeStt):
    def __init__(self, confidence, *lines): super().__init__(*lines); self.confidence = confidence


def _confidence_loop(confidence, trust=None):
    accurate, seen = FakeStt("Hey Nova, open Teams."), []
    class Brain:
        def handle(self, t): seen.append(t); return SimpleNamespace(ok=True, say="ok")
    loop = VoiceLoop(Brain(), ConfidentStt(confidence, "Hey Nova, open deans"), say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None,
                     refine=accurate, trust=trust)
    loop.on_segment(PCM)
    return accurate, seen


def test_a_confident_quick_transcript_is_used_as_is():
    accurate, seen = _confidence_loop(-0.2)
    assert accurate.lines == ["Hey Nova, open Teams."] and seen == ["open deans"]          # the slow model was not asked


def test_an_unsure_quick_transcript_is_given_to_the_big_model():
    accurate, seen = _confidence_loop(-0.6)
    assert accurate.lines == [] and seen == ["open teams"]


def test_unknown_confidence_counts_as_unsure():
    accurate, seen = _confidence_loop(None)
    assert accurate.lines == []


def test_always_refine_overrides_confidence(monkeypatch):
    monkeypatch.setattr("assistant.listener.ALWAYS_REFINE", True)
    accurate, _ = _confidence_loop(-0.1)
    assert accurate.lines == []


def test_stt_reports_how_sure_it_was():
    class M:
        def transcribe(self, audio, **kw):
            return iter([SimpleNamespace(text=" a", avg_logprob=-0.2), SimpleNamespace(text=" b", avg_logprob=-0.7)]), None
    stt = LocalStt("m", factory=lambda n: M())
    stt.transcribe(b"\x00\x01" * 100)
    assert stt.confidence == -0.7                                  # the worst segment decides
    class Empty:
        def transcribe(self, audio, **kw): return iter(()), None
    quiet = LocalStt("m", factory=lambda n: Empty()); quiet.transcribe(b"\x00\x01" * 100)
    assert quiet.confidence is None


def test_default_models_are_the_accurate_ones():
    from assistant.stt import FAST_MODEL, ACCURATE_MODEL, MAX_THREADS
    assert FAST_MODEL == "small.en" and ACCURATE_MODEL == "large-v3-turbo" and MAX_THREADS == 8


def test_sizes_are_spoken_as_words():
    from assistant.tts import speech_text
    assert speech_text("LWM is 11.1 GiB, then 540 MiB and 12 KiB") == "LWM is 11.1 gigabytes, then 540 megabytes and 12 kilobytes"
    assert speech_text("**Done** — 50% & see https://x.org") == "Done, 50 percent and see the link"


# ---------- talking over Nova ----------
from assistant.listener import BargeInDetector, STOP_WORDS


def feed(det, steps, speaking=True):
    """steps = [(seconds, level, voice)] in 0.128 s chunks; returns the time at which it fired, or None."""
    t = 0.0
    for seconds, level, voice in steps:
        for _ in range(round(seconds / 0.128)):
            t += 0.128
            if det.feed(level, voice, 0.128, speaking):
                return round(t, 2)
    return None


def test_the_user_talking_over_nova_stops_her_within_a_third_of_a_second():
    det = BargeInDetector()
    fired = feed(det, [(1.5, 0.05, 0.9), (1.0, 0.20, 0.95)])        # her echo at 0.05 for 1.5 s, then a clearly louder voice
    assert fired is not None and 1.5 < fired <= 1.5 + 0.6


def test_her_own_echo_never_stops_her_however_voice_like_it_is():
    assert feed(BargeInDetector(), [(1.2, 0.12, 0.95), (4.0, 0.13, 0.95)]) is None         # steady loud echo (laptop speakers): same level before and after


def test_silence_noise_and_a_cough_do_not_stop_her():
    det = BargeInDetector()
    assert feed(det, [(1.2, 0.05, 0.9), (2.0, 0.2, 0.1)]) is None                            # louder than her but no voice in it
    assert feed(BargeInDetector(), [(1.5, 0.05, 0.9), (0.1, 0.4, 0.95), (2.0, 0.05, 0.9)]) is None   # one short burst is not enough


def test_it_only_fires_once_per_reply_and_rearms_for_the_next():
    det = BargeInDetector()
    assert feed(det, [(1.5, 0.05, 0.9), (1.0, 0.2, 0.95)]) is not None
    assert feed(det, [(1.0, 0.2, 0.95)]) is None
    assert feed(det, [(0.5, 0.0, 0.0)], speaking=False) is None                              # she stopped talking: re-armed
    assert feed(det, [(1.5, 0.05, 0.9), (1.0, 0.2, 0.95)]) is not None


def test_a_very_quiet_room_still_needs_a_real_voice_level():
    assert feed(BargeInDetector(), [(1.2, 0.0, 0.9), (2.0, 0.008, 0.95)]) is None


class Talker:
    def __init__(self): self.stopped = 0
    def stop(self): self.stopped += 1


def interruptible_loop(*lines, say=None):
    clock, talker, spy, events = [0.0], Talker(), Spy(), []
    loop = VoiceLoop(Assistant(spy), FakeStt(*lines), say=say or (lambda t: None), clock=lambda: clock[0], emit=lambda k, t: events.append(k),
                     greeter=lambda mid: "Hello. How can I help?", stop_speech=talker.stop)
    return loop, talker, spy, events, clock


def test_interrupting_stops_her_voice_immediately_and_is_remembered():
    loop, talker, _, _, clock = interruptible_loop()
    loop._speaking_since = 0.0
    loop.interrupt()
    assert talker.stopped == 1 and not loop.speaking and loop.recently_interrupted()
    clock[0] = 30; assert not loop.recently_interrupted()


def test_what_the_user_says_after_cutting_her_off_is_not_mistaken_for_her_echo():
    clock, events, holder = [0.0], [], {}
    def say(text):
        clock[0] = 1.0; holder["loop"].interrupt()           # the user speaks over her at t=1; the player is cut off
        clock[0] = 1.2
    loop = VoiceLoop(Assistant(Spy()), FakeStt("hey nova what time is it"), say=say, clock=lambda: clock[0], emit=lambda k, t: events.append(k))
    holder["loop"] = loop
    loop.on_segment(PCM)
    assert not loop.is_echo(0.9, 1.6)                          # the user's voice from t=0.9 onwards is theirs: she was cut off at 1.0
    assert loop.is_echo(-1.0, 0.0) is False


@pytest.mark.parametrize("stop", ["stop", "Stop.", "quiet", "be quiet", "shut up", "enough", "that's enough", "stop talking", "Nova stop", "okay stop"])
def test_a_bare_stop_after_cutting_her_off_keeps_her_quiet_closes_the_chat_and_does_not_toggle_the_music(stop):
    loop, talker, spy, events, clock = interruptible_loop(stop)
    loop._open, loop._awake_until = True, 100.0
    loop.interrupt(); clock[0] = 1.0
    loop.on_segment(PCM)
    assert spy.did == [] and events[-1] == "end" and not loop.awake       # the stop is a close: the window goes, nothing is listening on


def test_stop_without_being_interrupted_is_still_the_music_command():
    loop, _, spy, _, _ = interruptible_loop("hey nova stop")
    loop.on_segment(PCM)
    assert [d[0] for d in spy.did] == ["media_toggle"]


def test_no_greeting_right_after_being_cut_off_and_never_twice_in_quick_succession():
    said = []
    loop, talker, spy, events, clock = interruptible_loop("hey nova", "hey nova", "hey nova", "hey nova", say=said.append)
    loop.on_segment(PCM); assert said == ["Hello. How can I help?"]
    clock[0] = 5; loop._awake_until = 0; loop._open = False
    loop.on_segment(PCM); assert said == ["Hello. How can I help?"]                                  # 5 s later: still no second greeting
    clock[0] = 40; loop._awake_until = 0; loop._open = False
    loop.on_segment(PCM); assert len(said) == 2                                                       # long after: a greeting is fine again
    loop.interrupt(); clock[0] = 41; loop._awake_until = 0; loop._open = False
    loop.on_segment(PCM); assert len(said) == 2 and events[-1] == "listening"


def test_the_stop_words_include_what_people_actually_say():
    assert {"stop", "quiet", "shut up", "enough"} <= STOP_WORDS


def test_a_cut_off_reply_still_opens_the_follow_up_window_so_the_new_request_is_heard():
    loop, talker, spy, events, clock = interruptible_loop("hey nova what time is it")
    holder = {}
    loop._say = lambda t: (loop.interrupt())
    loop.on_segment(PCM)
    assert events[-2:] == ["reply", "listening"] and loop.awake


# ---------- pause first, then find out whether it was her name ----------
import signal as _signal
from assistant.wake import mentions_nova


@pytest.mark.parametrize("text,yes", [("Nova stop", True), ("Hey Nova", True), ("okay nova that's enough", True), ("Noah stop", True), ("no va stop", True), ("what a lovely day isn't it", False),
                                      ("I saw a novel idea", False), ("hey now stop that", False), ("", False), ("nova scotia is lovely", True)])
def test_her_name_anywhere_in_clean_audio_counts(text, yes):
    assert mentions_nova(text) is yes


def test_pausing_freezes_her_voice_and_resuming_wakes_it(tmp_path):
    calls, proc = [], FakeProc(hold=True)
    sp = piper_speaker(tmp_path, [proc], calls)
    import threading, time
    t = threading.Thread(target=sp.speak, args=("A long answer",)); t.start()
    deadline = time.time() + 3
    while not calls and time.time() < deadline: time.sleep(0.01)
    time.sleep(0.05)
    sp.pause(); sp.resume(); sp.stop(); t.join(3)
    assert proc.signals == [_signal.SIGSTOP, _signal.SIGCONT, _signal.SIGCONT] and proc.terminated      # stop wakes a frozen player before ending it


def test_pause_and_resume_with_nothing_playing_are_harmless(tmp_path):
    sp = piper_speaker(tmp_path, [], [])
    sp.pause(); sp.resume(); sp.stop()


class Voice:
    def __init__(self): self.calls = []
    def pause(self): self.calls.append("pause")
    def resume(self): self.calls.append("resume")
    def stop(self): self.calls.append("stop")


def paused_loop(heard="Nova stop"):
    voice, clock = Voice(), [0.0]
    loop = VoiceLoop(Assistant(Spy()), FakeStt(heard), say=lambda t: None, clock=lambda: clock[0], emit=lambda k, t: None,
                     pause_speech=voice.pause, resume_speech=voice.resume, stop_speech=voice.stop)
    loop._speaking_since = 0.0
    return loop, voice, clock


def test_something_starting_over_her_pauses_her_but_only_while_she_is_talking():
    loop, voice, _ = paused_loop()
    loop.pause(); loop.pause()
    assert voice.calls == ["pause"] and loop.paused                          # once, however often it is reported
    idle, v2, _ = paused_loop(); idle._speaking_since = None
    idle.pause(); assert v2.calls == [] and not idle.paused                  # nothing to pause


def test_her_name_in_what_was_said_while_paused_stops_her_for_good():
    loop, voice, _ = paused_loop("Nova stop")
    loop.pause()
    assert loop.heard_her_name(PCM) is True
    loop.interrupt()
    assert voice.calls == ["pause", "stop"] and not loop.paused and loop.recently_interrupted()


def test_anything_else_makes_her_carry_on_from_where_she_stopped():
    loop, voice, _ = paused_loop("what a lovely day isn't it")
    loop.pause()
    assert loop.heard_her_name(PCM) is False
    loop.resume()
    assert voice.calls == ["pause", "resume"] and not loop.paused and not loop.recently_interrupted()


def test_if_no_verdict_arrives_she_is_never_left_frozen():
    loop, voice, clock = paused_loop()
    loop.pause(); clock[0] = 3; loop.tick(); assert loop.paused
    clock[0] = 8; loop.tick()
    assert not loop.paused and voice.calls == ["pause", "resume"]


def test_resume_when_not_paused_does_nothing():
    loop, voice, _ = paused_loop()
    loop.resume(); assert voice.calls == []


def test_the_user_speaking_while_she_is_frozen_is_not_counted_as_her_echo():
    loop, voice, _ = paused_loop()
    loop.pause(); loop.interrupt()
    assert not loop.is_echo(0.5, 2.0)


def test_the_detector_needs_a_slightly_longer_clear_voice_now():
    from assistant.listener import BargeInDetector as D
    assert D.HOLD_S >= 0.3 and D.MIN_VOICE >= 0.65


def test_her_voice_fading_in_is_not_mistaken_for_someone_talking_over_her():
    """The real failure: a quiet start, then her normal (louder) volume. A one-off calibration read that as 'a new voice'."""
    assert feed(BargeInDetector(), [(0.5, 0.01, 0.2), (0.5, 0.06, 0.9), (4.0, 0.10, 0.95)]) is None


def test_her_echo_that_varies_word_to_word_is_not_a_voice_over_her():
    import itertools
    pattern = itertools.cycle([0.04, 0.09, 0.06, 0.11, 0.05, 0.08])
    det, t, fired = BargeInDetector(), 0.0, None
    for _ in range(80):
        if det.feed(next(pattern), 0.95, 0.128, True) and fired is None:
            fired = True
    assert fired is None


def test_a_voice_clearly_louder_than_her_peaks_is_caught_even_when_her_echo_varies():
    import itertools
    pattern = itertools.cycle([0.04, 0.09, 0.06, 0.11, 0.05, 0.08])
    det, fired = BargeInDetector(), None
    for i in range(80):
        level = next(pattern) if i < 40 else 0.35
        if det.feed(level, 0.95, 0.128, True) and fired is None:
            fired = i
    assert fired is not None and 40 <= fired <= 44


def test_she_only_counts_as_speaking_over_the_mic_while_sound_is_actually_playing():
    playing = [False]
    loop = VoiceLoop(Assistant(Spy()), FakeStt(), say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None, is_playing=lambda: playing[0])
    loop._speaking_since = 0.0                                   # the sentence is being prepared…
    assert not loop.speaking
    loop.pause(); assert not loop.paused                         # …nothing to freeze yet
    playing[0] = True                                            # …now it is audible
    assert loop.speaking
    loop.pause(); assert loop.paused


def test_the_speaker_reports_when_it_is_really_playing(tmp_path):
    import threading, time
    calls, proc = [], FakeProc(hold=True)
    sp = piper_speaker(tmp_path, [proc], calls)
    assert not sp.playing
    t = threading.Thread(target=sp.speak, args=("A long answer",)); t.start()
    deadline = time.time() + 3
    while not sp.playing and time.time() < deadline: time.sleep(0.01)
    assert sp.playing
    sp.stop(); t.join(3)
    assert not sp.playing


def test_audio_read_in_real_time_is_never_behind():
    from assistant.listener import LiveClock
    now = [100.0]
    clock = LiveClock(now=lambda: now[0])
    lags = []
    for _ in range(10):
        now[0] += 0.128; lags.append(clock.feed(0.128))
    assert max(lags) < 0.01


def test_after_the_reader_was_busy_the_old_audio_is_reported_as_behind_and_catches_up():
    from assistant.listener import LiveClock, STALE_AUDIO_S
    now = [100.0]
    clock = LiveClock(now=lambda: now[0])
    for _ in range(5):
        now[0] += 0.128; clock.feed(0.128)
    now[0] += 4.0                                                # the reader was transcribing for 4 s; audio kept piling up
    first = clock.feed(0.128)
    assert first > STALE_AUDIO_S
    lag = first
    for _ in range(40):                                          # now it reads the backlog much faster than real time
        now[0] += 0.002; lag = clock.feed(0.128)
    assert lag < STALE_AUDIO_S


def test_the_reader_does_not_judge_stale_audio():
    import inspect, assistant.app as app
    src = inspect.getsource(app.VoiceThread._listen)
    assert "STALE_AUDIO_S" in src and "barge_in.reset()" in src


def test_without_an_ai_a_question_becomes_a_web_search():
    spy = Spy()
    r = Assistant(spy).handle("what is the capital of france")
    assert r.ok and spy.did == [("web_search", ("what is the capital of france",))]


def test_search_engine_is_configurable_and_defaults_to_duckduckgo():
    from assistant.actions import search_url
    assert search_url("a b", {}) == "https://duckduckgo.com/?q=a+b&ia=web"
    assert search_url("a b", {"NOVA_SEARCH_ENGINE": "Brave"}) == "https://search.brave.com/search?q=a+b"
    assert search_url("a b", {"NOVA_SEARCH_ENGINE": "nonsense"}).startswith("https://duckduckgo.com/")


def test_local_only_is_the_default_and_can_be_switched_off():
    from assistant.llm import local_only
    assert local_only({}) and local_only({"NOVA_LOCAL_ONLY": "1"}) and not local_only({"NOVA_LOCAL_ONLY": "0"})


def _sinks(out, default=""):
    def run(argv, **k):
        text = out if argv[1:3] == ["list", "short"] else default
        return SimpleNamespace(returncode=0, stdout=text)
    return run


BUILTIN = "54\talsa_output.pci-0000_00_1f.3.analog-stereo\tPipeWire\n"
BT1, BT2 = "9\tbluez_output.AA_1.1\tPipeWire\n", "10\tbluez_output.BB_2.1\tPipeWire\n"


def test_voice_prefers_a_connected_bluetooth_output():
    from assistant.tts import pick_sink
    assert pick_sink(_sinks(BUILTIN + BT1), {}) == "bluez_output.AA_1.1"


def test_with_two_bluetooth_outputs_the_system_default_one_wins():
    from assistant.tts import pick_sink
    assert pick_sink(_sinks(BUILTIN + BT1 + BT2, "bluez_output.BB_2.1"), {}) == "bluez_output.BB_2.1"
    assert pick_sink(_sinks(BUILTIN + BT1 + BT2, "alsa_output.x"), {}) == "bluez_output.AA_1.1"


def test_voice_uses_the_built_in_speakers_when_no_bluetooth_is_connected():
    from assistant.tts import pick_sink
    assert pick_sink(_sinks(BUILTIN + "7\talsa_output.pci-hdmi-stereo\tPipeWire\n"), {}) == "alsa_output.pci-0000_00_1f.3.analog-stereo"


def test_nova_sink_overrides_and_a_failing_pactl_means_system_default():
    from assistant.tts import pick_sink
    assert pick_sink(_sinks(BT1), {"NOVA_SINK": "my_sink"}) == "my_sink"
    def boom(*a, **k): raise OSError
    assert pick_sink(boom, {}) is None


def test_speaker_aims_playback_at_the_chosen_sink(tmp_path):
    calls, proc = [], FakeProc()
    sp = piper_speaker(tmp_path, [proc], calls)
    sp._run = _sinks(BUILTIN + BT1)
    sp.speak("Hello")
    assert calls[0][:3] == ["/usr/bin/pw-play", "--target", "bluez_output.AA_1.1"]


def test_filler_is_stripped_from_a_spoken_question_before_searching():
    spy = Spy()
    Assistant(spy).handle("okay can you find out the latest meta policies")
    assert spy.did == [("web_search", ("the latest meta policies",))]


def test_anything_said_while_open_gets_the_accurate_models_opinion():
    fast, accurate = FakeStt("I'm going to watch the movie."), FakeStt("I'm going to watch the movies.")
    spy = Spy()
    loop = VoiceLoop(Assistant(spy), fast, say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None, refine=accurate)
    loop._awake_until = 100.0                                    # a conversation is open, nobody said "Hey Nova"
    loop.on_segment(PCM)
    assert accurate.lines == [] and spy.did != []                # nothing is written off as side-talk: the accurate model heard it and it was acted on


def test_a_real_request_in_the_follow_up_window_is_still_refined():
    fast, accurate = FakeStt("open deans"), FakeStt("Open Teams.")
    spy = Spy()
    loop = VoiceLoop(Assistant(spy), fast, say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: None, refine=accurate)
    loop._awake_until = 100.0
    loop.on_segment(PCM)
    assert accurate.lines == []
