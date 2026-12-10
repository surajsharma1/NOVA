"""Only the wake-word detector stays resident: the heavy models load when a conversation needs them and are released when it ends."""
import threading
import time

from assistant.stt import BackgroundStt, LazyStt


class FakeModel:
    confidence, language = -0.2, "en"

    def __init__(self, name="m", **_):
        self.name = name

    def transcribe(self, pcm):
        return "hello"

    def try_transcribe(self, pcm):
        return "hel"


def test_the_quick_model_is_not_loaded_until_something_is_transcribed():
    loads = []
    stt = LazyStt("small.en", loader=lambda name, **a: loads.append(name) or FakeModel(name))
    assert not stt.loaded and loads == []
    assert stt.try_transcribe(b"\0\0") is None            # a guess never loads it
    assert loads == []
    assert stt.transcribe(b"\0\0") == "hello" and stt.confidence == -0.2 and loads == ["small.en"]
    assert stt.try_transcribe(b"\0\0") == "hel"


def test_closing_the_quick_model_frees_it_and_the_next_use_loads_it_again():
    loads = []
    stt = LazyStt("small.en", loader=lambda name, **a: loads.append(name) or FakeModel(name))
    stt.transcribe(b"\0\0")
    stt.close()
    assert not stt.loaded
    stt.transcribe(b"\0\0")
    assert len(loads) == 2


def test_closing_the_accurate_model_releases_it():
    stt = BackgroundStt("big", loader=lambda name, names=(): FakeModel(name), lazy=True, idle_s=0)
    stt.warm()
    assert stt.wait_loaded(2) and stt.loaded
    stt.close()
    assert not stt.loaded


def test_an_accurate_model_that_finishes_loading_after_close_is_dropped():
    gate = threading.Event()

    def slow(name, names=()):
        gate.wait(2)
        return FakeModel(name)

    stt = BackgroundStt("big", loader=slow, lazy=True, idle_s=0)
    stt.warm()
    stt.close()
    gate.set()
    time.sleep(0.2)
    assert not stt.loaded


def test_an_accurate_model_can_be_loaded_again_after_it_was_released():
    stt = BackgroundStt("big", loader=lambda name, names=(): FakeModel(name), lazy=True, idle_s=0)
    stt.warm(); assert stt.wait_loaded(2)
    stt.close(); assert not stt.loaded
    stt.warm(); assert stt.wait_loaded(2) and stt.loaded


def test_release_models_frees_every_heavy_part_and_keeps_them_reusable():
    from assistant import app, gemma
    closed = []

    class Part:
        def __init__(self, tag):
            self.tag = tag

        def close(self):
            closed.append(self.tag)

    app._models["stt"] = (Part("fast"), Part("accurate"))
    app._speaker_cache[:] = [Part("voice")]
    gen = object()
    brain = gemma.GemmaBrain(generator=None)
    brain._gen = gen                                      # as if loaded from disk
    try:
        app.release_models()
        assert closed == ["fast", "accurate", "voice"] and brain._gen is None
    finally:
        app._models.clear()
        app._speaker_cache.clear()


# ---- the listener: instant close, and the transcript on screen before the big model finishes ----
from types import SimpleNamespace

from assistant.core import Assistant
from assistant.listener import VoiceLoop

PCM = b"\x00\x01" * 1600


class _Spy:
    def __getattr__(self, name):
        return lambda *a: SimpleNamespace(ok=True, say=name)


class _Quick:
    def __init__(self, text, confidence):
        self.text, self.confidence = text, confidence

    def transcribe(self, pcm):
        return self.text


class _Big:
    """The accurate model: remembers whether it was asked, and what the screen showed at that moment."""

    def __init__(self, events, text="open firefox"):
        self.events, self.text, self.asked, self.shown_when_asked, self.confidence, self.language = events, text, 0, None, -0.1, "en"

    def transcribe(self, pcm):
        self.asked += 1
        self.shown_when_asked = [t for k, t in self.events if k == "heard"]
        return self.text

    def wait_loaded(self, timeout):
        return True

    def warm(self):
        pass


def _loop(quick, big_text="open firefox"):
    events = []
    big = _Big(events, big_text)
    loop = VoiceLoop(Assistant(_Spy()), quick, say=lambda t: None, clock=lambda: 0.0, emit=lambda k, t: events.append((k, t)), refine=big, greeter=lambda mid: "Hello.")
    loop.wake_now()                                       # a conversation is open: everything said is for her
    return loop, big, events


def test_a_confident_close_ends_the_conversation_without_asking_the_big_model():
    loop, big, events = _loop(_Quick("Nova close", -0.1))
    loop.on_segment(PCM, started=0.0)
    assert ("end", "explicit") in events and big.asked == 0


def test_an_unsure_close_is_still_checked_by_the_big_model():
    loop, big, events = _loop(_Quick("Nova close", -0.9), big_text="no")
    loop.on_segment(PCM, started=0.0)
    assert big.asked == 1


def test_what_was_heard_is_on_screen_before_the_big_model_has_finished():
    loop, big, events = _loop(_Quick("open fire fox", -0.8), big_text="open firefox")
    loop.on_segment(PCM, started=0.0)
    assert big.shown_when_asked == ["open fire fox"]      # shown first…
    assert [t for k, t in events if k == "heard"][-1] == "open firefox"       # …then replaced by the better reading


# ---- a question the AI cannot answer shows the web ----
class _Actions:
    def __init__(self):
        self.searched = []

    def web_search(self, query):
        self.searched.append(query)
        return SimpleNamespace(ok=True, say="Here is what I found for it")

    def __getattr__(self, name):
        return lambda *a: SimpleNamespace(ok=True, say=name)


class _Answerer:
    def __init__(self, say):
        self._say = say

    def ask(self, question):
        return SimpleNamespace(action=None, args={}, say=self._say)


def _ask(say, question="what is bitcoin trading at right now"):
    actions = _Actions()
    return Assistant(actions, answerer=_Answerer(say))._ask(question), actions


def test_an_ai_that_cannot_answer_opens_the_web_results():
    result, actions = _ask("I don't have access to real-time prices.")
    assert actions.searched and "Here is what I found" in result.say and result.say.startswith("I don't have access")


def test_an_ai_that_answers_does_not_open_anything():
    result, actions = _ask("Bitcoin is a digital currency.")
    assert actions.searched == [] and result.say == "Bitcoin is a digital currency."


# ---- the results panel: only a click opens the browser ----
def test_a_clicked_link_in_the_results_opens_the_real_browser_and_nothing_else_does(tmp_path):
    import PySide6.QtWidgets as W
    from PySide6.QtCore import QUrl
    from PySide6.QtWebEngineCore import QWebEnginePage
    from assistant.panel import PageTab
    app = W.QApplication.instance() or W.QApplication([])
    opened = []
    tab = PageTab(tmp_path, open_external=opened.append)
    kind = QWebEnginePage.NavigationType
    tab.page.acceptNavigationRequest(QUrl("https://example.com/story"), kind.NavigationTypeTyped, True)
    assert opened == []                                   # loading the results themselves opens nothing
    ok = tab.page.acceptNavigationRequest(QUrl("https://example.com/story"), kind.NavigationTypeLinkClicked, True)
    assert opened == ["https://example.com/story"] and ok is False
    tab.shutdown()
