import json

from assistant import gemma
from assistant.agent import Agent
from assistant.gemma_schema import developer_prompt


def agent_msgs(question, *rest):
    return [{"role": "system", "content": "x"}, {"role": "user", "content": question}, *rest]


class FakeBrain(gemma.GemmaBrain):
    def __init__(self, outputs, fallback=None):
        super().__init__(fallback=fallback, generator=object(), tokenizer=object())
        self.outputs, self.prompts = list(outputs), []

    def _generate(self, prompt):
        self.prompts.append(prompt)
        return self.outputs.pop(0)


class Fallback:
    def __init__(self): self.seen = []
    def complete(self, messages):
        self.seen.append(messages)
        return json.dumps({"say": "from the provider"})


def test_calls_are_written_the_way_the_model_was_trained():
    assert gemma.call_text("play_music", {"query": "daft punk", "platform": "youtube music"}) == \
        "<start_function_call>call:play_music{platform:<escape>youtube music<escape>,query:<escape>daft punk<escape>}<end_function_call>"
    assert gemma.call_text("volume_set", {"percent": 40, "flag": True}) == "<start_function_call>call:volume_set{flag:true,percent:40}<end_function_call>"


def test_parse_call_reads_strings_numbers_and_booleans():
    out = "<start_function_call>call:x{a:<escape> hi <escape>,n:40,b:true,f:1.5}<end_function_call>"
    assert gemma.parse_call(out) == ("x", {"a": "hi", "n": 40, "b": True, "f": 1.5})
    assert gemma.parse_call("hello") is None


def test_conversation_shows_the_model_the_current_request_and_its_results():
    msgs = agent_msgs("what is open", {"role": "assistant", "content": json.dumps({"tool": "list_windows", "args": {}})},
                      {"role": "user", "content": "TOOL RESULT (list_windows, ok): Open: Firefox"})
    prompt, ok = gemma.conversation(msgs)
    assert ok and prompt.startswith("<bos><start_of_turn>developer\n") and developer_prompt() in prompt
    assert prompt.endswith("<start_of_turn>model\n<start_function_call>call:list_windows{}<end_function_call><start_function_response>response:list_windows{value:<escape>Open: Firefox<escape>}<end_function_response>")


def test_a_tool_call_becomes_the_agents_json():
    brain = FakeBrain(["<start_function_call>call:volume_set{percent:40}<end_function_call>"])
    assert json.loads(brain.complete(agent_msgs("volume to 40"))) == {"tool": "volume_set", "args": {"percent": 40}}


def test_say_becomes_a_spoken_answer():
    brain = FakeBrain(["<start_function_call>call:say{text:<escape>Hello there<escape>}<end_function_call>"])
    assert json.loads(brain.complete(agent_msgs("hi"))) == {"say": "Hello there"}


def test_escalate_and_garbage_go_to_the_ai_provider():
    fb = Fallback()
    brain = FakeBrain(["<start_function_call>call:escalate{question:<escape>why is the sky blue<escape>}<end_function_call>", "nonsense"], fallback=fb)
    assert json.loads(brain.complete(agent_msgs("why is the sky blue"))) == {"say": "from the provider"}
    assert json.loads(brain.complete(agent_msgs("blah"))) == {"say": "from the provider"} and len(fb.seen) == 2


def test_errors_and_retry_nudges_go_to_the_provider_without_asking_the_small_model():
    fb = Fallback()
    brain = FakeBrain([], fallback=fb)
    msgs = agent_msgs("do it", {"role": "assistant", "content": json.dumps({"tool": "nope", "args": {}})},
                      {"role": "user", "content": "TOOL ERROR: there is no tool called nope. Use a different tool or answer."})
    assert json.loads(brain.complete(msgs)) == {"say": "from the provider"} and brain.prompts == []


def test_without_a_provider_it_says_so_instead_of_guessing():
    brain = FakeBrain(["<start_function_call>call:escalate{question:<escape>q<escape>}<end_function_call>"])
    assert json.loads(brain.complete(agent_msgs("q"))) == {"say": gemma.NO_AI}


def test_a_retrained_catalogue_is_refused(tmp_path):
    (tmp_path / gemma.PROMPT_FILE).write_text("an older catalogue")
    fb = Fallback()
    brain = gemma.GemmaBrain(fallback=fb, directory=tmp_path)
    assert json.loads(brain.complete(agent_msgs("hi"))) == {"say": "from the provider"}


def test_the_agent_runs_the_models_calls_through_the_toolbox_validation():
    class Tools:
        def catalogue(self): return ""
        def prepare(self, name, args):
            if name != "volume_set":
                raise ValueError("no such tool")
            return args
        def risk(self, name): return "safe"
        def call(self, name, args):
            from types import SimpleNamespace
            return SimpleNamespace(ok=True, text="Volume 40%")
    brain = FakeBrain(["<start_function_call>call:volume_set{percent:40}<end_function_call>", "<start_function_call>call:say{text:<escape>Volume is 40 percent.<escape>}<end_function_call>"])
    out = Agent(brain, Tools()).run("set the volume to forty percent")
    assert out.say == "Volume is 40 percent." and "Volume 40%" in brain.prompts[1]
