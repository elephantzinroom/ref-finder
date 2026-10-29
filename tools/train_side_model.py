"""DEVELOPER-ONLY (R6): train the muzzle-direction model of src/wrf/data/side_model.json from tools/side_labels (labels.json + halves.npz).

    python tools/train_side_model.py            # writes src/wrf/data/side_model.json and prints a hold-out check

The model: d = CLIP(left half of the picture) - CLIP(right half); score = d . w; score > 0 = the muzzle points LEFT. Because swapping the halves (a mirrored picture)
negates d and flips the label, every labelled picture also trains its mirror image (the "free example"): fit by ridge regression on d and -d. N pictures are not trained on.
Checked 2026-10-29 by training on one label set and testing on the other: 89 % and 96 % right on the clearly labelled pictures (full-picture CLIP minus its mirror:
50 %, nothing; the zero-shot half-crop prompts: 65 %).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "tools" / "side_labels"
OUT = ROOT / "src" / "wrf" / "data" / "side_model.json"
LAM = 0.1
MIN_SCORE = 0.3  # |score| needed to place a side (below: "No side")


def fit(d: np.ndarray, y: np.ndarray, lam: float = LAM) -> np.ndarray:
    keep = y != 0
    x, t = d[keep], y[keep]
    a, b = np.vstack([x, -x]), np.concatenate([t, -t])
    return np.linalg.solve(a.T @ a + lam * np.eye(a.shape[1]), a.T @ b)


def user_set() -> tuple[np.ndarray, np.ndarray]:
    """The pictures labelled with tools/label_sides.py: (left - right embedding difference, label); embeddings are cached in user_halves.npz by picture key."""
    labels = json.loads((LAB / "user_labels.json").read_text(encoding="utf-8"))["labels"] if (LAB / "user_labels.json").exists() else {}
    cache_file = LAB / "user_halves.npz"
    cache = {k: v for k, v in np.load(cache_file).items()} if cache_file.exists() else {}
    todo = [k for k in labels if k not in cache and (LAB / "pictures" / f"{k}.jpg").exists()]
    if todo:
        from wrf import orientation

        for k, h in zip(todo, orientation.half_embeddings([LAB / "pictures" / f"{k}.jpg" for k in todo])):
            if h is not None:
                cache[k] = h[0] - h[1]
        np.savez(cache_file, **cache)
    keys = [k for k in labels if k in cache]
    d = np.stack([cache[k] for k in keys]) if keys else np.zeros((0, 512), dtype=np.float32)
    y = np.array([{"L": 1.0, "R": -1.0, "N": 0.0}[labels[k]["v"]] for k in keys])
    return d, y


def cross_check(d: np.ndarray, y: np.ndarray, folds: int = 5) -> None:
    """Held-out accuracy: each picture is scored by a model that never saw it (k-fold). Reports the accuracy on the clear pictures with and without the "only when confident" limit."""
    order = np.random.default_rng(0).permutation(len(y))
    score = np.zeros(len(y))
    for f in range(folds):
        te = order[f::folds]
        tr = np.setdiff1d(order, te)
        score[te] = d[te] @ fit(d[tr], y[tr])
    clear = y != 0
    right = np.sign(score) == y
    sure = np.abs(score) >= MIN_SCORE
    print(f"held-out ({folds}-fold) on {int(clear.sum())} clear pictures: {right[clear].mean():.0%} right if every picture gets a side")
    if (clear & sure).any():
        print(f"  with 'only when confident' (|score| >= {MIN_SCORE}): a side is placed on {(clear & sure).sum() / clear.sum():.0%} of them, {right[clear & sure].mean():.0%} of those are right")
    unclear = ~clear
    if unclear.any():
        print(f"  the {int(unclear.sum())} 'no side' pictures: {(~sure[unclear]).mean():.0%} correctly left without a side")


def main() -> int:
    z = np.load(LAB / "halves.npz")
    labels = json.loads((LAB / "labels.json").read_text(encoding="utf-8"))["labels"]
    d = z["left"] - z["right"]
    y = np.array([{"L": 1.0, "R": -1.0, "N": 0.0}[v] for v in labels])
    half = len(y) // 2
    for name, (tr, te) in {"first half -> second": (slice(0, half), slice(half, None)), "second half -> first": (slice(half, None), slice(0, half))}.items():
        w = fit(d[tr], y[tr])
        s, t = d[te] @ w, y[te]
        lr = t != 0
        print(f"{name}: {(np.sign(s[lr]) == t[lr]).mean():.0%} right on {int(lr.sum())} clear pictures")
    ud, uy = user_set()
    if len(uy):
        d, y = np.vstack([d, ud]), np.concatenate([y, uy])
        print(f"plus {len(uy)} pictures labelled with tools/label_sides.py ({int((uy != 0).sum())} clear)")
    cross_check(d, y)
    w = fit(d, y)
    OUT.write_text(json.dumps({"min_score": MIN_SCORE, "lambda": LAM, "trained_on": int((y != 0).sum()), "w": [round(float(v), 5) for v in w]}), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({int((y != 0).sum())} labelled pictures, plus their mirrors)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
