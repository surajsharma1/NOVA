"""LoRA fine-tune of FunctionGemma on NOVA's tool calls.

    python tools/functiongemma/train.py [--base models/nova-functiongemma-v3] [--epochs 3] [--lr 2e-4] [--batch 8] [--out models/nova-functiongemma]

Only the function-call spans (<start_function_call> … <end_function_call>) are learned; the prompt and tool results are context. The loss is
computed on those positions only, because the 262k-word vocabulary would otherwise need gigabytes for logits on a 4 GB GPU.
The result is merged back into a plain model, so NOVA loads it with transformers alone (no peft needed at run time)."""
import argparse
import json
import math
import random
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

from fgcommon import CALL_END, CALL_START, render

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "models" / "functiongemma-270m-it"
MAX_LEN = 1100


def encode(tokenizer, messages: list) -> dict:
    """Token ids plus labels that are -100 everywhere except the function calls the model must produce."""
    text = render(tokenizer, messages)
    enc = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
    spans, pos = [], 0
    while (a := text.find(CALL_START, pos)) != -1:
        b = text.find(CALL_END, a) + len(CALL_END)
        spans.append((a, b))
        pos = b
    labels = [tid if any(s <= o0 and o1 <= e for s, e in spans) and o1 > o0 else -100 for tid, (o0, o1) in zip(enc["input_ids"], enc["offset_mapping"])]
    ids = enc["input_ids"][:MAX_LEN]
    return {"input_ids": ids, "labels": labels[:MAX_LEN]}


def load(path, tokenizer) -> list:
    return [encode(tokenizer, json.loads(line)["messages"]) for line in Path(path).read_text().splitlines() if line.strip()]


def collate(batch: list, pad_id: int, device):
    longest = max(len(b["input_ids"]) for b in batch)
    ids = torch.full((len(batch), longest), pad_id)
    labels = torch.full((len(batch), longest), -100)
    mask = torch.zeros((len(batch), longest), dtype=torch.long)
    for i, b in enumerate(batch):
        n = len(b["input_ids"])
        ids[i, :n], labels[i, :n], mask[i, :n] = torch.tensor(b["input_ids"]), torch.tensor(b["labels"]), 1
    return ids.to(device), labels.to(device), mask.to(device)


def loss_on_calls(model, ids, labels, mask) -> torch.Tensor:
    inner = model.base_model.model                              # the Gemma3ForCausalLM under the LoRA wrapper
    hidden = inner.model(input_ids=ids, attention_mask=mask).last_hidden_state[:, :-1]
    target = labels[:, 1:]
    keep = target != -100
    logits = inner.lm_head(hidden[keep]).float()
    return torch.nn.functional.cross_entropy(logits, target[keep])


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=str(BASE), help="the model to start from: the original FunctionGemma, or an earlier Nova model to teach it more tools")
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(HERE.parents[1] / "models" / "nova-functiongemma"))
    ap.add_argument("--throttle", type=float, default=0.0, help="rest this fraction of every step (0.5 = GPU busy about half the time: cooler, quieter, kinder to wifi/bluetooth)")
    ap.add_argument("--threads", type=int, default=2, help="CPU threads for PyTorch")
    ap.add_argument("--save-every", type=int, default=100, help="write a resumable checkpoint every N steps")
    ap.add_argument("--checkpoint", default=str(HERE / "logs" / "checkpoint.pt"))
    opts = ap.parse_args(argv)
    torch.manual_seed(opts.seed)
    torch.set_num_threads(opts.threads)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(opts.base)
    model = AutoModelForCausalLM.from_pretrained(opts.base, dtype=torch.bfloat16, attn_implementation="eager").to(device)
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(r=opts.rank, lora_alpha=opts.rank * 2, lora_dropout=0.05, task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    model.print_trainable_parameters()
    train, val = load(Path(opts.data) / "train.jsonl", tokenizer), load(Path(opts.data) / "val.jsonl", tokenizer)
    params = [p for p in model.parameters() if p.requires_grad]
    optimiser = torch.optim.AdamW(params, lr=opts.lr, weight_decay=0.01)
    steps_total = opts.epochs * math.ceil(len(train) / opts.batch)
    warm = max(10, steps_total // 20)
    schedule = torch.optim.lr_scheduler.LambdaLR(optimiser, lambda s: min(1, (s + 1) / warm) * 0.5 * (1 + math.cos(math.pi * min(1, s / steps_total))))
    started, step = time.time(), 0
    ckpt = Path(opts.checkpoint)
    if ckpt.exists():                                           # carry on after a crash or reboot
        saved = torch.load(ckpt, map_location=device)
        model.load_state_dict(saved["lora"], strict=False)
        optimiser.load_state_dict(saved["optimiser"]), schedule.load_state_dict(saved["schedule"])
        step = saved["step"]
        print(f"resumed from step {step}", flush=True)
    per_epoch = math.ceil(len(train) / opts.batch)
    for epoch in range(opts.epochs):
        model.train()
        order = list(train)
        random.Random(opts.seed + epoch).shuffle(order)          # the same order every run, so a resume skips exactly the batches already done
        first = max(0, step - epoch * per_epoch)
        for b in range(first, per_epoch):
            if step >= (epoch + 1) * per_epoch:
                break
            t0 = time.time()
            i = b * opts.batch
            ids, labels, mask = collate(order[i:i + opts.batch], tokenizer.pad_token_id, device)
            loss = loss_on_calls(model, ids, labels, mask)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimiser.step(), schedule.step(), optimiser.zero_grad(set_to_none=True)
            step += 1
            if step % opts.save_every == 0:
                ckpt.parent.mkdir(parents=True, exist_ok=True)
                torch.save({"lora": {k: v for k, v in model.state_dict().items() if "lora_" in k}, "optimiser": optimiser.state_dict(),
                            "schedule": schedule.state_dict(), "step": step}, str(ckpt) + ".tmp")
                Path(str(ckpt) + ".tmp").replace(ckpt)           # a crash mid-write never corrupts the last good checkpoint
            if opts.throttle > 0:
                time.sleep((time.time() - t0) * opts.throttle / (1 - opts.throttle))
            if step % 25 == 0:
                print(f"epoch {epoch + 1} step {step}/{steps_total} loss {loss.item():.4f} {time.time() - started:.0f}s", flush=True)
        model.eval()
        with torch.no_grad():
            losses = [loss_on_calls(model, *collate(val[j:j + opts.batch], tokenizer.pad_token_id, device)).item() for j in range(0, len(val), opts.batch)]
        print(f"== epoch {epoch + 1} validation loss {sum(losses) / len(losses):.4f}", flush=True)
    merged = model.merge_and_unload()
    Path(opts.out).mkdir(parents=True, exist_ok=True)
    merged.save_pretrained(opts.out)
    tokenizer.save_pretrained(opts.out)
    print("saved", opts.out)
    ckpt.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
