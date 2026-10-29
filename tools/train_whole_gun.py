"""DEVELOPER-ONLY (0.20.5): train the "whole gun in the picture" check of src/wrf/data/whole_gun.json.

    python tools/train_whole_gun.py            # train, print the held-out check, write the model

Whole gun = muzzle to grip / stock all in the frame; a close-up is only a shot where part of the gun is cut off or a detail is the subject. A logistic regression on the
CLIP image embedding (512 numbers). Training pictures (hand-labelled by looking at them, tools/whole_gun/labels.json): the user's close-up pictures of tools/side_labels
(whole / part), the user's Side-views pictures (whole by definition) and close-ups of the 0.20.x panel boards. The score is the probability "whole gun"; sorter.decide
keeps a picture with a score of config.WHOLE_GUN_MIN or more out of Close-ups.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
LAB = ROOT / "tools" / "side_labels"
OUT = ROOT / "src" / "wrf" / "data" / "whole_gun.json"
LABELS = ROOT / "tools" / "whole_gun" / "labels.json"
LAM = 0.05
SHARPNESS = 3.0  # score -> probability: sigmoid(SHARPNESS * score)


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


def fit(x: np.ndarray, y: np.ndarray, lam: float = LAM):
    """Class-balanced ridge regression to +1 (whole) / -1 (part) on unit-length embeddings: (weights, bias). The score is mapped to 0..1 with a sigmoid."""
    t = np.where(y > 0, 1.0, -1.0)
    weight = np.where(y > 0, 0.5 / max((y > 0).sum(), 1), 0.5 / max((y == 0).sum(), 1)) * len(y)
    a = np.hstack([x, np.ones((len(x), 1))])
    d = np.diag(weight)
    reg = lam * np.eye(a.shape[1])
    reg[-1, -1] = 0.0
    sol = np.linalg.solve(a.T @ d @ a + reg, a.T @ d @ t)
    return sol[:-1], float(sol[-1])


def main() -> int:
    import train_side_model as t
    from wrf import classify

    spec = json.loads(LABELS.read_text(encoding="utf-8"))
    labels = t.user_labels()
    items: list[tuple[Path, float]] = []
    keys = spec["closeups"]  # [key, ...] in the order of the contact sheet
    for idx, value in spec["closeup_labels"].items():
        items.append((LAB / "pictures" / f"{keys[int(idx)]}.jpg", 1.0 if value == "W" else 0.0))
    for k, v in labels.items():
        if t.where(v["name"])[0] == "side":
            items.append((LAB / "pictures" / f"{k}.jpg", 1.0))
    for name, value in spec.get("extra", {}).items():
        items.append((Path(name), 1.0 if value == "W" else 0.0))
    items = [(p, y) for p, y in items if p.exists()]
    emb = classify.encode_images([str(p) for p, _ in items])
    x = np.asarray(emb, dtype=np.float64)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    y = np.array([v for _, v in items])
    order = np.random.default_rng(0).permutation(len(y))
    score = np.zeros(len(y))
    for f in range(5):
        te = order[f::5]
        tr = np.setdiff1d(order, te)
        w, b = fit(x[tr], y[tr])
        score[te] = sigmoid(SHARPNESS * (x[te] @ w + b))
    from_close = np.array([str(p).endswith(".jpg") and p.parent == LAB / "pictures" for p, _ in items])
    part, whole = y == 0, y == 1
    for th in (0.3, 0.4, 0.5, 0.6, 0.7):
        print(f"threshold {th}: parts called whole {(score[part] >= th).sum()}/{part.sum()}, whole guns kept {(score[whole] >= th).sum()}/{whole.sum()}")
    w, b = fit(x, y)
    OUT.write_text(json.dumps({"trained_on": len(y), "whole": int(whole.sum()), "part": int(part.sum()), "bias": round(float(b), 5), "sharpness": SHARPNESS, "w": [round(float(v), 5) for v in w]}), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({len(y)} pictures: {int(whole.sum())} whole, {int(part.sum())} part)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
