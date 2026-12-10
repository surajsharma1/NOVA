"""Build the FunctionGemma training data from phrasebook.py.

    python tools/functiongemma/gen_dataset.py [--per-spec 40] [--seed 7] [--out tools/functiongemma/data]

Writes train.jsonl / val.jsonl / test.jsonl. Each line: {"messages": [...]} with roles user / assistant(tool_calls) / tool / assistant(tool_calls say).
  train  seen wording x seen values
  val    seen wording x values never seen in training (new app names, songs, files…)
  test   wording never seen in training (a fifth of every tool's phrasings are held out) x any values
Every call is checked against the real tool signatures, so the model is never taught an argument Nova would refuse."""
import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phrasebook import ESCALATE, FILLERS, POLITE_PREFIX, POLITE_SUFFIX, POOLS, SAY, SPECS  # noqa: E402
from schema import REQUIRED, tool_specs  # noqa: E402
from section_examples import EXAMPLES as _SEED_EXAMPLES  # noqa: E402
from section_examples_a import EXAMPLES_A  # noqa: E402
from section_examples_b import EXAMPLES_B  # noqa: E402
from section_examples_c import EXAMPLES_C  # noqa: E402


def _all_section_examples() -> list:
    """Every phrasing for NOVA's own sections, each phrase once (the first writer's call wins), in a stable order."""
    seen, out = set(), []
    for text, tool, args in [*_SEED_EXAMPLES, *EXAMPLES_A, *EXAMPLES_B, *EXAMPLES_C]:
        if text.lower() not in seen:
            seen.add(text.lower())
            out.append((text, tool, args))
    return out


SECTION_EXAMPLES = _all_section_examples()

QUESTION_WORDS = {"what", "what's", "which", "how", "how's", "is", "am", "why", "where", "do", "does", "who", "tell", "are"}
QUESTION_PREFIX = ["", "", "", "hey ", "nova ", "so ", "okay ", "um "]
SLOT = re.compile(r"\{(\w+)\}")
HEARING_SLIPS = {"firefox": "fire fox", "konsole": "console", "kate": "cate", "spotify": "spotifi", "youtube": "you tube", "github": "get hub", "wikipedia": "wiki pedia"}
SECTION_REPEATS = 2                 # each section phrasing is shown this many times (lightly reworded)
SEEN_FRACTION_HELD_OUT = 5          # one in five phrasings / values is held out


def bucket(text: str) -> int:
    return int(hashlib.md5(text.encode()).hexdigest(), 16) % SEEN_FRACTION_HELD_OUT


def pair(entry):
    """(spoken, canonical). A bare "40" is spoken as 40 and passed as the number 40."""
    if isinstance(entry, tuple):
        return entry
    return (entry, int(entry)) if entry.isdigit() else (entry, entry)


def draw(rng, slot: str, held_out: bool):
    """A (spoken, canonical) value for `slot`; held_out=True takes only values reserved for validation, False only those used for training."""
    pool = [pair(e) for e in POOLS[slot]]
    side = [e for e in pool if (bucket(str(e[1])) == 0) == held_out]
    return rng.choice(side or pool)


def render_call(name: str, args: dict) -> dict:
    return {"role": "assistant", "tool_calls": [{"type": "function", "function": {"name": name, "arguments": args}}]}


def tool_message(name: str, text: str) -> dict:
    return {"role": "tool", "name": name, "content": text}


def validate(name: str, args: dict, specs: dict) -> None:
    params = specs[name]
    missing = [k for k, (_, d) in params.items() if d is REQUIRED and k not in args]
    extra = [k for k in args if k not in params]
    wrong = [k for k, v in args.items() if k in params and not isinstance(v, params[k][0])]
    if missing or extra or wrong:
        raise ValueError(f"bad call {name}{args}: missing={missing} extra={extra} wrong_type={wrong}")


def fill(rng, template: str, arg_map: dict, held_out: bool):
    spoken_vals, canon_vals = {}, {}
    for slot in set(SLOT.findall(template)) | {s for v in arg_map.values() if isinstance(v, str) for s in SLOT.findall(v)}:
        spoken_vals[slot], canon_vals[slot] = draw(rng, slot, held_out)
    spoken = template.format(**spoken_vals)
    args = {}
    for key, value in arg_map.items():
        if not isinstance(value, str):
            args[key] = value
        elif (m := re.fullmatch(r"(-?)\{(\w+)\}", value)):
            args[key] = -canon_vals[m.group(2)] if m.group(1) else canon_vals[m.group(2)]
        else:
            args[key] = value.format(**canon_vals)
        if args[key] == "":
            del args[key]                                    # an empty value means "use the default"
    return spoken, args


def phrase(rng, text: str) -> str:
    """Wrap a command the way people really say it, and sometimes mishear a word, as speech recognition does."""
    question = text.split(" ", 1)[0] in QUESTION_WORDS
    prefix = rng.choice(QUESTION_PREFIX if question else POLITE_PREFIX)
    suffix = rng.choice(POLITE_SUFFIX) if "please" not in prefix + text else ""
    text = prefix + text + suffix
    if rng.random() < 0.08:
        text = rng.choice(FILLERS) + text
    if rng.random() < 0.12:
        for right, wrong in HEARING_SLIPS.items():
            text = text.replace(right, wrong) if right in text else text
    return text.strip()


def single_step(rng, sp, specs, held_out: bool, test_wording: bool):
    side = [t for t in sp.templates if (bucket(t) == 0) == test_wording] or list(sp.templates)
    spoken, args = fill(rng, rng.choice(side), sp.args, held_out)
    validate(sp.tool, args, specs)
    return {"messages": [{"role": "user", "content": phrase(rng, spoken)}, render_call(sp.tool, args)]}


def say_example(rng, text: str, reply: str) -> dict:
    return {"messages": [{"role": "user", "content": phrase(rng, text) if rng.random() < 0.3 else text}, render_call("say", {"text": reply})]}


def escalate_example(rng, question: str) -> dict:
    return {"messages": [{"role": "user", "content": phrase(rng, question) if rng.random() < 0.3 else question}, render_call("escalate", {"question": question})]}


def chains(rng, specs) -> list:
    """Multi-step conversations: a call, its result, the next call, and the final spoken answer."""
    out = []
    windows = rng.choice(["Open: Firefox (active), Konsole, Kate, Spotify", "Open: Chrome (active), VS Code, Dolphin", "Open: Konsole (active), Firefox"])
    pct, free = rng.choice([(51, 124), (87, 31), (23, 310), (64, 90)])
    disk = f"/home: {pct}% used, {free} GB free"
    app = rng.choice(["Kdenlive", "VLC", "Okular", "Krita", "Audacity"])
    purpose = rng.choice(POOLS["purpose"])
    fname, path = rng.choice(POOLS["filename"]), rng.choice(POOLS["path"])
    song = pair(rng.choice(POOLS["song"]))[1]
    q = pair(rng.choice(POOLS["query"]))[1]
    site = pair(rng.choice(POOLS["site"]))[1]
    cmd = rng.choice(POOLS["command"])
    missing_spoken, missing = pair(rng.choice(POOLS["app"]))

    def convo(user, *steps, final):
        msgs = [{"role": "user", "content": phrase(rng, user)}]
        for name, args, result in steps:
            validate(name, args, specs)
            msgs += [render_call(name, args), tool_message(name, result)]
        msgs.append(render_call("say", {"text": final}))
        return {"messages": msgs}

    out += [
        convo("what apps are open and is my disk almost full", ("list_windows", {}, windows), ("disk_usage", {}, disk),
              final=f"{windows.split(': ')[1].split(',')[0].replace(' (active)', '')} is in front, and your disk is {pct} percent full with {free} gigabytes free."),
        convo("how's my disk and what's using the cpu", ("disk_usage", {}, disk), ("top_processes", {}, "firefox 31% cpu, code 12% cpu"),
              final=f"Disk is {pct} percent full. Firefox is using the most CPU."),
        convo(f"open the {purpose}", ("find_apps", {"query": purpose}, f"{app} ({app})"), ("open_app", {"app": app.lower()}, f"Opened {app}"), final=f"Opened {app}."),
        convo(f"i need a {purpose}, open the best one", ("find_apps", {"query": purpose}, f"{app} ({app})"), ("open_app", {"app": app.lower()}, f"Opened {app}"), final=f"Opening {app}."),
        convo(f"find {fname} and open it", ("find_files", {"name": fname}, f"{path}"), ("open_path", {"path": path}, f"Opened {path}"), final=f"Opened {path.split('/')[-1]}."),
        convo(f"look up {q} and show me the page", ("search_web", {"query": q}, f"1. {q} - guide (https://example.com/guide)"), ("show_page", {"url": "https://example.com/guide"}, "Showing the page"),
              final="Here is the page."),
        convo(f"search {site} for {q} then play {song}", ("site_search", {"site": site, "query": q}, f"Opened {site} search"), ("play_music", {"query": song}, f"Playing {song} on Spotify"),
              final=f"Searched {site} and started {song}."),
        convo(f"run {cmd} and tell me what it says", ("run_command", {"command": cmd}, "ok: output shown"), final="Done, that ran fine."),
        convo(f"switch to {pair(rng.choice(POOLS['app']))[1]} and take a screenshot", ("switch_to", {"app": "firefox"}, "Switched to Firefox"), ("screenshot", {}, "Saved to ~/Pictures/Screenshots"),
              final="Switched and saved a screenshot."),
        convo("how much battery is left and what time is it", ("battery", {}, "Battery 64%, discharging"), ("time", {}, "It is 14:05"), final="Battery is 64 percent, and it is two oh five."),
        convo(f"open {missing_spoken}", ("open_app", {"app": missing}, f"FAILED: no app named {missing}"), ("find_apps", {"query": missing}, f"{app} ({app})"),
              ("open_app", {"app": app.lower()}, f"Opened {app}"), final=f"Opened {app}."),
    ]
    return out


def build(per_spec: int, seed: int) -> dict:
    rng, specs = random.Random(seed), tool_specs()
    data = {"train": [], "val": [], "test": []}
    for sp in SPECS:
        n = per_spec * sp.weight
        for _ in range(n):
            data["train"].append(single_step(rng, sp, specs, held_out=False, test_wording=False))
        for _ in range(max(2, n // 8)):
            data["val"].append(single_step(rng, sp, specs, held_out=True, test_wording=False))
        for _ in range(max(2, n // 6)):
            data["test"].append(single_step(rng, sp, specs, held_out=rng.random() < 0.3, test_wording=True))
    for text, reply in SAY:
        side = "val" if bucket(text) == 0 else "train"
        for _ in range(3 if side == "train" else 1):
            data[side].append(say_example(rng, text, reply))
    for question in ESCALATE:
        side = "val" if bucket(question) == 0 else "train"
        for _ in range(3 if side == "train" else 1):
            data[side].append(escalate_example(rng, question))
    for text, tool, args in SECTION_EXAMPLES:                # NOVA's own sections (notes, docker, meetings…): wording split like everything else
        validate(tool, args, specs)
        where = {0: "val", 1: "test"}.get(bucket(text), "train")
        for _ in range(SECTION_REPEATS if where == "train" else 1):
            data[where].append({"messages": [{"role": "user", "content": phrase(rng, text) if rng.random() < 0.5 else text}, render_call(tool, args)]})
    for _ in range(per_spec * 2):
        data["train"].extend(chains(rng, specs))
    seen = set()
    for split in ("train", "val", "test"):                   # no sentence may appear in two splits
        unique = []
        for ex in data[split]:
            key = (ex["messages"][0]["content"].lower(), json.dumps(ex["messages"][1:], sort_keys=True))
            if key not in seen:
                seen.add(key)
                unique.append(ex)
        data[split] = unique
    train_text = {ex["messages"][0]["content"].lower() for ex in data["train"]}
    data["val"] = [e for e in data["val"] if e["messages"][0]["content"].lower() not in train_text]
    data["test"] = [e for e in data["test"] if e["messages"][0]["content"].lower() not in train_text]
    for split in data.values():
        rng.shuffle(split)
    return data


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-spec", type=int, default=70)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "data"))
    opts = ap.parse_args(argv)
    out = Path(opts.out)
    out.mkdir(parents=True, exist_ok=True)
    data = build(opts.per_spec, opts.seed)
    for split, rows in data.items():
        (out / f"{split}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
        print(f"{split}: {len(rows)}")


if __name__ == "__main__":
    main()
