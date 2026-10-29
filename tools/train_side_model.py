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
    w = fit(d, y)
    OUT.write_text(json.dumps({"min_score": MIN_SCORE, "lambda": LAM, "trained_on": int((y != 0).sum()), "w": [round(float(v), 5) for v in w]}), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({int((y != 0).sum())} labelled pictures, plus their mirrors)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
