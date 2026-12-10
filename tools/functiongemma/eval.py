"""Score a model on held-out NOVA requests.

    python tools/functiongemma/eval.py [--model models/nova-functiongemma] [--splits val test gold]

Every assistant step of every conversation is predicted from the true history (so one wrong step cannot hide the next).
  tool   the right function was chosen
  exact  the right function AND exactly the right arguments (what must reach ~100%)
Failures are listed so the phrasebook can be extended where the model is weak."""
import argparse
import json
from collections import Counter
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from fgcommon import parse_call, prompt_for_step

HERE = Path(__file__).resolve().parent
DEFAULT_MODEL = HERE.parents[1] / "models" / "nova-functiongemma"
END_CALL = "<end_function_call>"


def steps(example: dict):
    """(history, expected name, expected args) for each assistant call in a conversation."""
    msgs = example["messages"]
    for i, m in enumerate(msgs):
        if m["role"] == "assistant":
            call = m["tool_calls"][0]["function"]
            yield msgs[:i], call["name"], call["arguments"]


def same_call(want_name: str, want_args: dict, got) -> bool:
    """Exact match, except where two answers do the same thing: free-text replies (say), and open_app / switch_to (open_app also brings an open app to the front)."""
    if not got:
        return False
    name, args = got
    if want_name == "say":
        return name == "say" and bool(str(args.get("text", "")).strip())
    if {want_name, name} == {"open_app", "switch_to"}:
        return args == want_args
    return name == want_name and args == want_args


def generate(model, tokenizer, prompts: list, device, batch: int = 16) -> list:
    tokenizer.padding_side = "left"
    stop = tokenizer.convert_tokens_to_ids(END_CALL)
    outs = []
    for i in range(0, len(prompts), batch):
        enc = tokenizer(prompts[i:i + batch], return_tensors="pt", padding=True, add_special_tokens=False).to(device)
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=160, do_sample=False, eos_token_id=[stop, tokenizer.eos_token_id], pad_token_id=tokenizer.pad_token_id)
        outs += tokenizer.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=False)
    return outs


def score(model, tokenizer, device, examples: list):
    cases = [(h, n, a) for ex in examples for h, n, a in steps(ex)]
    outs = generate(model, tokenizer, [prompt_for_step(tokenizer, h) for h, _, _ in cases], device)
    tool_ok = exact_ok = 0
    misses, per_tool = [], Counter()
    for (hist, name, args), raw in zip(cases, outs):
        got = parse_call(raw.replace("<pad>", "").replace("<eos>", ""))
        tool_hit = bool(got) and got[0] == name
        exact_hit = same_call(name, args, got)
        tool_hit = tool_hit or exact_hit
        tool_ok += tool_hit
        exact_ok += exact_hit
        per_tool[name] += not exact_hit
        if not exact_hit:
            misses.append((hist[0]["content"] if hist else "", name, args, got))
    return len(cases), tool_ok, exact_ok, misses, per_tool


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--splits", nargs="+", default=["val", "test", "gold"])
    ap.add_argument("--show", type=int, default=12)
    opts = ap.parse_args(argv)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(opts.model)
    model = AutoModelForCausalLM.from_pretrained(opts.model, dtype=torch.bfloat16).to(device).eval()
    for split in opts.splits:
        path = Path(opts.data) / f"{split}.jsonl"
        if not path.exists():
            continue
        examples = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        n, tool_ok, exact_ok, misses, per_tool = score(model, tokenizer, device, examples)
        print(f"\n[{split}] {n} steps  tool {tool_ok / n:.1%}  exact {exact_ok / n:.1%}")
        for user, name, args, got in misses[:opts.show]:
            print(f"  ✗ {user!r}\n      want {name}{args}\n      got  {got}")
        if per_tool:
            print("  most missed:", per_tool.most_common(5))


if __name__ == "__main__":
    main()
