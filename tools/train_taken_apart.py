"""DEVELOPER-ONLY (0.20.5): train the "gun taken apart / frame or receiver without its slide or barrel" check of src/wrf/data/taken_apart.json.

    python tools/train_taken_apart.py

The old "disassembled" score (CLIP prompts, limit 0.9) misses a field-stripped pistol (0.56) and a loose frame (0.16) but scores whole rifles 0.8, so lowering its limit
would move whole guns; this is a second check, trained like tools/train_whole_gun.py (balanced ridge regression on the CLIP embedding). Positives (looked at by hand):
pictures of a gun taken apart, parts laid out, exploded drawings, frames / receivers alone, from the boards of the 0.20.x panel; negatives: whole guns (the user's
Side-views pictures and the whole guns found in the Disassembled folders). tools/whole_gun/taken_apart.json lists the files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
LAB = ROOT / "tools" / "side_labels"
OUT = ROOT / "src" / "wrf" / "data" / "taken_apart.json"
SPEC = ROOT / "tools" / "whole_gun" / "taken_apart.json"


def main() -> int:
    import train_side_model as t
    import train_whole_gun as tw
    from wrf import classify

    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    items: list[tuple[Path, float]] = [(Path(p), 1.0) for p in spec["positive"]] + [(Path(p), 0.0) for p in spec["negative"]]
    for k, v in t.user_labels().items():
        if t.where(v["name"])[0] == "side":
            items.append((LAB / "pictures" / f"{k}.jpg", 0.0))
    items = [(p, y) for p, y in items if p.exists()]
    x = np.asarray(classify.encode_images([str(p) for p, _ in items]), dtype=np.float64)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    y = np.array([v for _, v in items])
    order = np.random.default_rng(0).permutation(len(y))
    score = np.zeros(len(y))
    for f in range(5):
        te = order[f::5]
        tr = np.setdiff1d(order, te)
        w, b = tw.fit(x[tr], y[tr])
        score[te] = tw.sigmoid(tw.SHARPNESS * (x[te] @ w + b))
    pos, neg = y == 1, y == 0
    for th in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        print(f"threshold {th}: taken-apart found {(score[pos] >= th).sum()}/{pos.sum()}, whole guns wrongly called taken apart {(score[neg] >= th).sum()}/{neg.sum()}")
    w, b = tw.fit(x, y)
    OUT.write_text(json.dumps({"trained_on": len(y), "positive": int(pos.sum()), "negative": int(neg.sum()), "bias": round(float(b), 5), "sharpness": tw.SHARPNESS, "w": [round(float(v), 5) for v in w]}), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({len(y)} pictures: {int(pos.sum())} taken apart, {int(neg.sum())} whole)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
