"""Far-field, always-listening and bilingual behaviour:
  - a wake phrase the keyword spotter heard is not thrown away because Whisper was unsure of one short word (real log: scores -0.82, -0.87, -1.07)
  - Hindi speech is translated to English and acted on; she answers in English until asked, then in Hindi, and "English" switches back
  - the echo-cancelling microphone is preferred, and music reaches it only if the speakers go through the canceller"""
from types import SimpleNamespace

import pytest

from assistant import mic, translate
from assistant.core import Assistant
from assistant.kws import MAX_THRESHOLD, KeywordSpotter, WakeClassifier
from assistant.listener import GATED_WAKE_MIN_LOGPROB, LANGUAGE_ACK, VoiceLoop, requested_language
from assistant.stt import LocalStt
from assistant.tts import Speaker, is_hindi

PCM = b"\x00\x01" * 1600


class Stt:
    def __init__(self, *heard):
        self.heard, self.confidence = list(heard), None

    def transcribe(self, pcm):
        text, self.confidence = self.heard.pop(0)
        return text


class Kws:
    last_score = 0.99

    def find(self, pcm):
        return 0


class Spy:
    def __getattr__(self, name):
        return lambda *a: SimpleNamespace(ok=True, say=name)


class Refine:
    """The accurate model: says `text`, and which language it heard."""

    def __init__(self, text, confidence=-0.3, language="en"):
        self.text, self.confidence, self.language = text, confidence, language

    def warm(self):
        pass

    def wait_loaded(self, timeout):
        return True

    def transcribe(self, pcm):
        return self.text


class Hindi:
    """A translator that knows three sentences."""
    table = {"Opening Firefox.": "फ़ायरफ़ॉक्स खुल रहा है।", "Hello.": "नमस्ते।"}

    def from_english(self, text, language):
        return self.table.get(text, text)


def make(*heard, kws=None, refine=None, translator=None):
    events, spoken = [], []
    loop = VoiceLoop(Assistant(Spy()), Stt(*heard), say=spoken.append, clock=lambda: 0.0, emit=lambda k, t: events.append((k, t)),
                     greeter=lambda mid: "Hello.", kws=kws, refine=refine, translator=translator)
    return loop, events, spoken


# ---------- the keyword spotter's word counts ----------
@pytest.mark.parametrize("score", [-0.82, -0.87, -1.07])
def test_a_call_the_spotter_also_heard_is_answered_even_when_whisper_was_unsure(score):
    loop, events, _ = make(("Hey Nova.", score), kws=Kws())
    loop.on_segment(PCM, 0.0)
    assert ("greet", "Hello.") in events


def test_a_call_the_spotter_heard_is_still_refused_when_the_transcript_is_junk():
    loop, events, _ = make(("Hey Nova.", GATED_WAKE_MIN_LOGPROB - 0.3), kws=Kws())
    loop.on_segment(PCM, 0.0)
    assert not any(k == "greet" for k, _ in events)


def test_without_the_spotter_the_original_strict_gate_still_applies():
    loop, events, _ = make(("Hey Nova.", -0.87))
    loop.on_segment(PCM, 0.0)
    assert not any(k == "greet" for k, _ in events)


def test_the_spotter_fires_from_a_lower_score_than_the_one_it_was_trained_at():
    clf = WakeClassifier(mean=0, std=1, w1=0, b1=0, w2=0, b2=0, threshold=0.8)
    assert KeywordSpotter(None, clf, min(clf.threshold, MAX_THRESHOLD)).threshold == MAX_THRESHOLD == 0.6


# ---------- Hindi in ----------
def test_a_call_in_hindi_acts_on_its_translation_even_though_the_translation_drops_her_name():
    refine = Refine("Stop the music.", language="hi")
    loop, events, _ = make(("Hello.", -1.5), kws=Kws(), refine=refine)
    loop.on_segment(PCM, 0.0)
    assert ("heard", "Stop the music.") in events


def test_hindi_said_while_she_is_open_is_translated_before_it_is_acted_on():
    refine = Refine("open firefox", language="hi")
    loop, events, _ = make(("gibberish", -1.9), refine=refine)
    loop.wake_now()
    loop.on_segment(PCM, 0.0)
    assert ("heard", "open firefox") in events


class FakeModel:
    """Whisper stand-in. Hindi audio: forced English gives poor romanised text, detection + decoding gives Devanagari."""

    def __init__(self, language, script="गाना बंद करो", prob=0.95):
        self.language, self.script, self.prob, self.calls = language, script, prob, []

    def transcribe(self, audio, **kw):
        self.calls.append(kw["language"])
        spoken = kw["language"] or self.language
        if spoken == "en" and self.language != "en":
            return iter([SimpleNamespace(text=" Kana bund karo. ", avg_logprob=-1.8)]), None
        text = self.script if spoken != "en" else " Stop the song. "
        return iter([SimpleNamespace(text=text, avg_logprob=-0.2)]), SimpleNamespace(language=spoken, language_probability=self.prob)


class Mt:
    def to_english(self, text, language):
        return "Stop the song." if language == "hi" else ""


def test_the_accurate_model_translates_what_is_not_english():
    model = FakeModel("hi")
    stt = LocalStt("m", factory=lambda name: model, multilingual=True, translator=Mt())
    assert stt.transcribe(b"\x00\x01" * 100) == "Stop the song."
    assert stt.language == "hi" and stt.confidence is None and model.calls[-1] is None     # one pass: the language was detected in it


def test_hindi_the_detector_filed_under_a_neighbouring_language_is_read_again_as_hindi():
    model = FakeModel("ta", script="நோவா கானா")             # detected as Tamil: written in the Tamil alphabet
    model.transcribe_orig = model.transcribe

    def transcribe(audio, **kw):
        if kw["language"] == "hi":
            model.calls.append("hi")
            return iter([SimpleNamespace(text="गाना बंद करो", avg_logprob=-0.2)]), SimpleNamespace(language="hi", language_probability=1.0)
        return model.transcribe_orig(audio, **kw)
    model.transcribe = transcribe
    stt = LocalStt("m", factory=lambda name: model, multilingual=True, translator=Mt())
    assert stt.transcribe(b"\x00\x01" * 100) == "Stop the song." and stt.language == "hi" and model.calls[-1] == "hi"


def test_english_is_left_alone_and_costs_no_second_pass():
    model = FakeModel("en")
    stt = LocalStt("m", factory=lambda name: model, multilingual=True, translator=Mt())
    model.calls.clear()
    assert stt.transcribe(b"\x00\x01" * 100) == "Stop the song." and stt.language == "en" and model.calls == [None]


def test_english_mistaken_for_hindi_by_the_detector_is_read_as_english():
    model = FakeModel("hi", script="Nova stop")            # detector says Hindi, but the words come out in Latin letters
    stt = LocalStt("m", factory=lambda name: model, multilingual=True, translator=Mt())
    stt.transcribe(b"\x00\x01" * 100)
    assert stt.language == "en" and model.calls[-1] == "en"


def test_a_detector_that_is_unsure_is_not_believed():
    stt = LocalStt("m", factory=lambda name: FakeModel("hi", prob=0.4), multilingual=True, translator=Mt())
    assert stt.transcribe(b"\x00\x01" * 100) == "Kana bund karo." and stt.language == "en"


def test_the_quick_english_only_model_never_goes_looking_for_another_language():
    model = FakeModel("hi")
    stt = LocalStt("m", factory=lambda name: model, translator=Mt())
    assert stt.transcribe(b"\x00\x01" * 100) == "Kana bund karo." and stt.language == "en"


def test_without_a_translation_model_nova_stays_english():
    stt = LocalStt("m", factory=lambda name: FakeModel("hi"), multilingual=True, translator=SimpleNamespace(to_english=lambda t, l: ""))
    assert stt.transcribe(b"\x00\x01" * 100) == "Kana bund karo."


# ---------- Hindi out, only when asked ----------
@pytest.mark.parametrize("said,language", [("speak in Hindi", "hi"), ("Please reply in Hindi from now on", "hi"), ("talk to me in Hindi", "hi"), ("switch to hindi voice", "hi"),
                                           ("speak English", "en"), ("switch back to English", "en"), ("go back to english please", "en"),
                                           ("what is the capital of France", None), ("don't talk in Hindi", None), ("no, not Hindi", None), ("translate this into Hindi", None)])
def test_which_language_was_asked_for(said, language):
    assert requested_language(said) == language


def test_she_answers_in_english_until_hindi_is_asked_for():
    loop, _, spoken = make(("Hey Nova open firefox", -0.2), translator=Hindi())
    loop.on_segment(PCM, 0.0)
    assert loop.reply_language == "en" and all(not is_hindi(t) for t in spoken)


def test_asking_her_to_speak_hindi_gets_a_polite_english_answer_and_replies_stay_english():
    loop, events, spoken = make(("Hey Nova speak in Hindi", -0.2), ("hello", -0.2), ("speak English", -0.2), translator=Hindi())
    loop.on_segment(PCM, 0.0)
    assert loop.reply_language == "en" and spoken[-1] == LANGUAGE_ACK["hi"] == "I only speak English, but I understand Hindi."
    loop.on_segment(PCM, 1.0)
    assert spoken[-1] == "Hello." and not is_hindi(spoken[-1])           # nothing is translated into Hindi: what is shown is what is said, in English
    loop.on_segment(PCM, 2.0)
    assert loop.reply_language == "en" and spoken[-1] == LANGUAGE_ACK["en"]


def test_a_reply_that_cannot_be_translated_is_still_spoken():
    boom = SimpleNamespace(from_english=lambda t, l: (_ for _ in ()).throw(RuntimeError("no memory")))
    loop, _, spoken = make(("Hey Nova speak in Hindi", -0.2), ("hello", -0.2), translator=boom)
    loop.on_segment(PCM, 0.0)
    loop.on_segment(PCM, 1.0)
    assert spoken[-1] == "Hello."


# ---------- the translator itself ----------
class Tok:
    def encode(self, text, add_special_tokens=False):
        return SimpleNamespace(tokens=text.split())

    def token_to_id(self, t):
        return t

    def decode(self, ids):
        return " ".join(ids)


class Engine:
    def __init__(self):
        self.seen = []

    def translate_batch(self, batch, target_prefix, **kw):
        self.seen.append((batch[0][0], target_prefix[0][0], batch[0][1:-1]))
        return [SimpleNamespace(hypotheses=[[target_prefix[0][0], *("T:" + w for w in batch[0][1:-1])]])]


def test_translation_goes_a_sentence_at_a_time_with_the_right_language_codes():
    engine = Engine()
    t = translate.Translator(engine=engine, tokenizer=Tok())
    assert t.to_english("गाना बंद करो। अगला चलाओ", "hi") == "T:गाना T:बंद T:करो। T:अगला T:चलाओ"
    assert [(s, d) for s, d, _ in engine.seen] == [("hin_Deva", "eng_Latn")] * 2
    assert t.from_english("Hello there.", "hi") == "T:Hello T:there." and engine.seen[-1][:2] == ("eng_Latn", "hin_Deva")


def test_an_unsupported_language_is_not_translated():
    assert translate.Translator(engine=Engine(), tokenizer=Tok()).to_english("hello", "xx") == ""


def test_no_installed_model_means_no_translator(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert translate.installed() is False


# ---------- the Hindi voice ----------
@pytest.mark.parametrize("text,hindi", [("नमस्ते, मैं नोवा हूँ।", True), ("Opening Firefox.", False), ("", False), ("ठीक है, Firefox खुल रहा है", True)])
def test_devanagari_is_read_by_the_hindi_voice_and_everything_else_by_the_english_one(text, hindi):
    assert is_hindi(text) is hindi


class FakeVoice:
    def __init__(self):
        self.said = []

    def synthesize_wav(self, text, w, syn_config=None):
        self.said.append(text)
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(b"\x00\x00" * 160)


class Proc:
    def wait(self, timeout=None): return 0
    def terminate(self): pass


def speaker(tmp_path, english, hindi):
    (tmp_path / "hi_IN-priyamvada-medium.onnx").write_bytes(b"x")
    (tmp_path / "en_US-lessac-high.onnx").write_bytes(b"x")
    voices = {"hi_IN-priyamvada-medium.onnx": hindi, "en_US-lessac-high.onnx": english}
    s = Speaker(voice_loader=lambda p: voices[p.name], which=lambda name: "/usr/bin/pw-play" if name == "pw-play" else None, voice_path=tmp_path,
                popen=lambda *a, **k: Proc(), run=lambda *a, **k: SimpleNamespace(returncode=1, stdout=""))
    s._load_piper = lambda p: voices[p.name]
    return s


def test_only_english_replies_are_spoken_and_devanagari_never_is(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_VOICE", "piper")
    english, hindi = FakeVoice(), FakeVoice()
    s = speaker(tmp_path, english, hindi)
    s.speak("Opening Firefox.")
    s.speak("फ़ायरफ़ॉक्स खुल रहा है।")
    assert english.said == ["Opening Firefox."] and hindi.said == []          # replies are English only: a Devanagari reply is never spoken


def test_without_the_hindi_voice_devanagari_is_not_garbled_through_the_english_one(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_VOICE", "piper")
    english = FakeVoice()
    s = speaker(tmp_path, english, None)
    (tmp_path / "hi_IN-priyamvada-medium.onnx").unlink()
    s.speak("नमस्ते")
    assert english.said == []


# ---------- hearing from across the room, and through music ----------
def sources(*names):
    out = "".join(f"Source #{i}\n\tName: {n}\n\tDescription: {n}\n" for i, n in enumerate(names))
    return lambda argv, **kw: SimpleNamespace(returncode=0, stdout=out)


def test_the_echo_cancelling_microphone_is_preferred_over_the_bare_one():
    run = sources("alsa_input.pci-0000_00_1f.3.analog-stereo", mic.CLEAN_MIC)
    assert mic.pick_source(run=run, env={})[0] == mic.CLEAN_MIC


def test_an_explicit_choice_still_beats_the_clean_microphone():
    run = sources("alsa_input.usb-mic", mic.CLEAN_MIC)
    assert mic.pick_source(run=run, env={}, chosen="alsa_input.usb-mic")[0] == "alsa_input.usb-mic"


def test_without_the_clean_microphone_the_builtin_one_is_used():
    assert mic.pick_source(run=sources("alsa_input.pci-0000_00_1f.3.analog-stereo"), env={})[0].startswith("alsa_input.")


@pytest.mark.parametrize("sink,ready", [(mic.ECHO_SINK, True), ("alsa_output.pci-0000_00_1f.3.analog-stereo", False)])
def test_music_is_only_cancelled_when_the_speakers_go_through_the_canceller(sink, ready):
    assert mic.echo_cancel_ready(run=lambda argv, **kw: SimpleNamespace(returncode=0, stdout=sink + "\n")) is ready


# ---------- her name, listened for all the time in the raw stream ----------
import numpy as np

from assistant.kws import RATE, RollingSpotter
from core.vad import WIN, VadSegmenter


class Scorer:
    """Stands in for the keyword spotter: scores are queued, and every call is counted."""
    threshold = 0.6

    def __init__(self, *scores):
        self.queue, self.calls, self.sizes = list(scores), 0, []

    def scores(self, pcm):
        self.calls += 1
        self.sizes.append(len(pcm))
        return np.array([self.queue.pop(0) if self.queue else 0.0])


SECOND = b"\x00\x01" * RATE


def test_her_name_in_the_raw_stream_is_noticed():
    r = RollingSpotter(Scorer(0.1, 0.95))
    fired = [r.feed(SECOND, True) for _ in range(3)]
    assert fired == [False, True, False] and r.last_score == 0.95


def test_nothing_is_evaluated_while_the_room_is_silent():
    scorer = Scorer(0.99)
    r = RollingSpotter(scorer)
    assert not any(r.feed(SECOND, False) for _ in range(5)) and scorer.calls == 0


def test_it_does_not_fire_again_for_the_same_call_within_the_cooldown():
    r = RollingSpotter(Scorer(*[0.99] * 20))
    fired = [r.feed(b"\x00\x01" * (RATE // 2), True) for _ in range(12)]          # 6 s of audio in half-second chunks
    assert sum(fired) == 3 and fired[1]                                              # first at 1 s (it needs EVERY_S of audio), then once per COOLDOWN_S


def test_only_the_last_few_seconds_are_kept_and_evaluated():
    scorer = Scorer()
    r = RollingSpotter(scorer)
    for _ in range(10):
        r.feed(SECOND, True)
    assert len(r.recent()) == int(RollingSpotter.WINDOW_S * RATE) * 2 and max(scorer.sizes) == len(r.recent())


class ConstVad:
    def __init__(self, p): self.p = p
    def prob(self, frame): return self.p


def test_audio_the_detector_missed_can_open_a_segment_that_then_ends_normally():
    seg = VadSegmenter(ConstVad(0.0), end_silence=0.2, min_speech=0.1)
    heard = b"\x05\x00" * (RATE * 2)                       # two seconds nobody's detector called speech
    seg.adopt(heard)
    assert seg.speaking
    out = list(seg.feed(b"\x00\x00" * (RATE // 2)))        # then half a second of quiet closes it
    assert len(out) == 1 and len(out[0]) >= len(heard) - 2 * WIN * 2


def test_adopting_never_shortens_a_segment_that_is_already_longer():
    seg = VadSegmenter(ConstVad(1.0), end_silence=5, max_s=60)
    list(seg.feed(b"\x05\x00" * (RATE * 4)))
    before = len(seg.snapshot())
    seg.adopt(b"\x05\x00" * RATE)
    assert len(seg.snapshot()) == before


def test_translator_gives_its_memory_back_after_idle(tmp_path, monkeypatch):
    import sys
    import types
    from assistant import translate
    made = []

    class Engine:
        def translate_batch(self, *a, **k):
            return [types.SimpleNamespace(hypotheses=[["", "a"]])]

    class Tok:
        def encode(self, *a, **k): return types.SimpleNamespace(tokens=["x"])
        def token_to_id(self, t): return 1
        def decode(self, ids): return "hello"
        @classmethod
        def from_file(cls, p): return cls()

    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(Translator=lambda *a, **k: made.append(1) or Engine()))
    monkeypatch.setitem(sys.modules, "tokenizers", types.SimpleNamespace(Tokenizer=Tok))
    monkeypatch.setattr(translate, "IDLE_UNLOAD_S", 0.05)
    t = translate.Translator(directory=tmp_path)
    assert t.to_english("नमस्ते", "hi") == "hello"
    import time
    time.sleep(0.3)
    assert t._engine is None                       # released
    assert t.to_english("नमस्ते", "hi") == "hello" and len(made) == 2     # and loads again on the next Hindi sentence


def test_an_engine_that_was_handed_in_is_never_released(tmp_path, monkeypatch):
    from assistant import translate
    monkeypatch.setattr(translate, "IDLE_UNLOAD_S", 0.01)
    t = translate.Translator(directory=tmp_path, engine=object(), tokenizer=object())
    t._release_later()
    assert t._timer is None


def test_only_english_and_hindi_are_ever_considered():
    from types import SimpleNamespace
    from assistant.languages import normalise
    pick = LocalStt._english_or_hindi
    korean_noise = SimpleNamespace(language="ko", language_probability=0.5, all_language_probs=[("ko", 0.5), ("en", 0.3), ("hi", 0.1), ("ja", 0.1)])
    assert pick(korean_noise)[0] == "en"                                   # other languages are not options: English unless Hindi clearly wins
    hindi_as_tamil = SimpleNamespace(language="ta", language_probability=0.6, all_language_probs=[("ta", 0.6), ("hi", 0.3), ("en", 0.05), ("ko", 0.05)])
    assert pick(hindi_as_tamil)[0] == "hi"
    assert [normalise(v) for v in ("hi", "en", "en,hi", "hi,en", "", "fr", "en,fr")] == ["hi", "en", "en,hi", "en,hi", "en,hi", "en,hi", "en,hi"]


def test_english_only_never_detects_or_translates():
    model = FakeModel("hi")
    stt = LocalStt("m", factory=lambda name: model, multilingual=True, translator=Mt(), languages="en")
    stt.transcribe(b"\x00\x01" * 100)
    assert model.calls[-1] == "en" and stt.language == "en"
