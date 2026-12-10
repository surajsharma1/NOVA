"""Trains the "Hey Nova" classifier (assistant/kws.py) on the features from build_dataset.py, in numpy only, and reports how it does on voices it never
saw. Writes the weights to ~/.local/share/nova/models/wake/hey_nova.npz (or --out).

    PYTHONPATH=. .venv/bin/python tools/wake/train.py WORKDIR [--out FILE] [--epochs N]

Reading the report: "recall" = of the held-out voices saying the wake phrase, how many were caught; "false/h" = how often per hour of ordinary speech and
noise the detector would fire by mistake (pass 2, the speech model, then rejects most of those). The threshold chosen is the lowest-false-alarm one
that still catches at least TARGET_RECALL of the unseen voices, because a missed "Hey Nova" is worse than one extra confirmation."""
import argparse
from pathlib import Path

import numpy as np

from assistant import kws

TARGET_RECALL = 0.95
ROW_S = kws.EMB_STEP_S
THRESHOLDS = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def init(rng, n_in, hidden):
    return {"w1": rng.normal(0, np.sqrt(2 / n_in), (n_in, hidden)).astype(np.float32), "b1": np.zeros(hidden, np.float32),
            "w2": rng.normal(0, np.sqrt(1 / hidden), hidden).astype(np.float32), "b2": np.float32(0)}


def forward(p, x):
    h = np.maximum(x @ p["w1"] + p["b1"], 0.0)
    return h, 1.0 / (1.0 + np.exp(-np.clip(h @ p["w2"] + p["b2"], -30, 30)))


def train(x, y, epochs=25, hidden=64, lr=2e-3, decay=1e-4, batch=512, seed=0):
    """Mini-batch Adam on weighted cross-entropy (wake rows are rare, so they weigh more) with a little weight decay."""
    rng = np.random.default_rng(seed)
    mean, std = x.mean(0), x.std(0) + 1e-6
    xn = ((x - mean) / std).astype(np.float32)
    p = init(rng, x.shape[1], hidden)
    pos_w = float(np.clip((len(y) - y.sum()) / max(y.sum(), 1) / 4, 1, 20))
    m = {k: np.zeros_like(v) for k, v in p.items()}
    v2 = {k: np.zeros_like(v) for k, v in p.items()}
    step = 0
    for epoch in range(epochs):
        order, total = rng.permutation(len(xn)), 0.0
        for i in range(0, len(order), batch):
            idx = order[i:i + batch]
            xb, yb = xn[idx], y[idx].astype(np.float32)
            h, out = forward(p, xb)
            wgt = np.where(yb > 0, pos_w, 1.0).astype(np.float32)
            err = (out - yb) * wgt / len(idx)
            total += float(-(wgt * (yb * np.log(out + 1e-7) + (1 - yb) * np.log(1 - out + 1e-7))).sum())
            dh = np.outer(err, p["w2"]) * (h > 0)
            grads = {"w2": h.T @ err + decay * p["w2"], "b2": err.sum(), "w1": xb.T @ dh + decay * p["w1"], "b1": dh.sum(0)}
            step += 1
            for k in p:
                m[k] = 0.9 * m[k] + 0.1 * grads[k]
                v2[k] = 0.999 * v2[k] + 0.001 * grads[k] ** 2
                p[k] = p[k] - lr * (m[k] / (1 - 0.9 ** step)) / (np.sqrt(v2[k] / (1 - 0.999 ** step)) + 1e-8)
        print(f"  epoch {epoch + 1:2d}/{epochs}  loss {total / len(xn):.4f}", flush=True)
    return kws.WakeClassifier(mean.astype(np.float32), std.astype(np.float32), p["w1"], p["b1"], p["w2"], np.float32(p["b2"]))


def per_clip(scores, clip, y):
    """One verdict per utterance: its highest score, and whether it was a wake phrase (any row labelled 1)."""
    ids = np.unique(clip)
    order = np.argsort(clip, kind="stable")
    bounds = np.searchsorted(clip[order], ids)
    top = np.maximum.reduceat(scores[order], bounds)
    woke = np.maximum.reduceat(y[order], bounds) > 0
    rows = np.diff(np.append(bounds, len(clip)))
    return top, woke, rows


def choose_threshold(rows) -> float:
    """`rows`: (threshold, recall) in ascending threshold order. The HIGHEST threshold that still reaches TARGET_RECALL (fewest false alarms), else the lowest."""
    ok = [t for t, recall in rows if recall >= TARGET_RECALL]
    return max(ok) if ok else min(t for t, _ in rows)


def report(model, x, y, clip):
    scores = model.score(x)
    top, woke, rows = per_clip(scores, clip, y)
    hours = float(rows[~woke].sum()) * ROW_S / 3600
    print(f"\nunseen voices: {int(woke.sum())} wake utterances, {int((~woke).sum())} others ({hours:.2f} h of audio)")
    print("  threshold  recall  false/h")
    rows = []
    for t in THRESHOLDS:
        recall, false = float((top[woke] >= t).mean()), float((top[~woke] >= t).sum()) / max(hours, 1e-9)
        print(f"     {t:.1f}     {recall:6.1%}  {false:7.1f}")
        rows.append((t, recall))
    return choose_threshold(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--out", type=Path, default=kws.model_dir() / kws.WEIGHTS_FILE)
    ap.add_argument("--epochs", type=int, default=25)
    a = ap.parse_args()
    d = np.load(a.workdir / "features.npz")
    x, y, held, clip = d["x"], d["y"], d["held_out"], d["clip"]
    print(f"{len(x)} rows, {int(y.sum())} wake; training on {int((~held).sum())}, testing on {int(held.sum())} rows from unseen voices")
    model = train(x[~held], y[~held], epochs=a.epochs)
    model.threshold = report(model, x[held], y[held], clip[held])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    model.save(a.out)
    print(f"\nthreshold {model.threshold}: saved to {a.out}")


if __name__ == "__main__":
    main()
