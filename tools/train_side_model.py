"""DEVELOPER-ONLY (R6): train the muzzle-direction model of src/wrf/data/side_model.json from tools/side_labels.

    python tools/train_side_model.py                       # train on all labels, report the held-out check, write the model
    python tools/train_side_model.py --rollback            # put back the labels file and the model of before the last training
    python tools/train_side_model.py --drop-section closeups,wear      # remove those sections' labels from the labels file (backed up first), then train
    python tools/train_side_model.py --drop-board walther-p99          # ... or the labels of whole boards
    python tools/train_side_model.py --target 0.92         # how often a placed side must be right (sets the thresholds)

The model: d = CLIP(left half of the picture) - CLIP(right half); score = d . w; score > 0 = the muzzle points LEFT. Because swapping the halves (a mirrored picture)
negates d and flips the label, every labelled picture also trains its mirror image: fit by ridge regression on d and -d. "No side" (N) pictures are not trained on.
Labels: tools/side_labels/labels.json + halves.npz (the first 146 pictures) and user_labels.json (tools/label_sides.py; a picture's section and board are in its path).
Thresholds: a side is only placed when |score| >= min_score. The check (5-fold, every picture scored by a model that never saw it) also picks, per group, the
smallest threshold at which the placed sides are right at least TARGET of the time; close-ups get a stricter one of their own when they need it ("section_min").
Safety: before every training the labels file and the current model are copied to tools/side_labels/backup/<time>/ ; --rollback restores the newest copy.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "tools" / "side_labels"
BACKUP = LAB / "backup"
OUT = ROOT / "src" / "wrf" / "data" / "side_model.json"
OUT_BOX = ROOT / "src" / "wrf" / "data" / "side_model_box.json"  # --use-box writes here and never touches OUT (the flag-off app keeps the whole-frame model)
USER = LAB / "user_labels.json"
LAM = 0.1
DEFAULT_MIN = 0.3
TARGET = 0.95  # of the clear pictures that get a side, this share must be right
MAX_N_SHARE = 0.10  # close-ups only: at most this share of the pictures that get a side may be "no side" pictures
GRID = [round(0.1 + 0.05 * i, 2) for i in range(0, 40)]
CLOSEUPS = "closeups"


def fit(d: np.ndarray, y: np.ndarray, lam: float = LAM) -> np.ndarray:
    keep = y != 0
    x, t = d[keep], y[keep]
    a, b = np.vstack([x, -x]), np.concatenate([t, -t])
    return np.linalg.solve(a.T @ a + lam * np.eye(a.shape[1]), a.T @ b)


def where(name: str) -> tuple[str, str]:
    """(section, board) from a picture's path: ...\\output\\<board>\\<section>\\NN_site.jpg (extra\\<section> counts as the section)."""
    parts = [p for p in name.replace("\\", "/").split("/") if p]
    if len(parts) < 3:
        return "", ""
    section = parts[-2].lower()
    board = parts[-4] if parts[-3] == "extra" and len(parts) > 3 else parts[-3]
    return section, board


def user_labels() -> dict:
    return json.loads(USER.read_text(encoding="utf-8"))["labels"] if USER.exists() else {}


def backup() -> Path:
    """Copy the labels file and the current model to backup/<time>/ (kept, never overwritten)."""
    folder = BACKUP / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    for f in (USER, OUT):
        if f.exists():
            shutil.copyfile(f, folder / f.name)
    return folder


def rollback() -> int:
    folders = sorted(p for p in BACKUP.glob("*") if p.is_dir() and not p.name.endswith("-used")) if BACKUP.exists() else []
    if not folders:
        print("Nothing to roll back: no backup folder yet.")
        return 1
    newest = folders[-1]
    for f, target in ((newest / USER.name, USER), (newest / OUT.name, OUT)):
        if f.exists():
            shutil.copyfile(f, target)
            print(f"restored {target.name} from {newest.name}")
    newest.rename(newest.with_name(newest.name + "-used"))  # (the next rollback goes one step further back)
    return 0


def drop(sections: set[str], boards: set[str]) -> int:
    labels = user_labels()
    keep = {k: v for k, v in labels.items() if where(v.get("name", ""))[0] not in sections and where(v.get("name", ""))[1] not in boards}
    USER.write_text(json.dumps({"labels": keep}, indent=1), encoding="utf-8", newline="\n")
    return len(labels) - len(keep)


def embeddings(use_box: bool = False) -> tuple[np.ndarray, np.ndarray, list[str], list[str]]:
    """(d, y, section per picture, board per picture): the 146 first pictures (no section known: "whole") then the user's. `use_box` (0.27): the halves of the gun's box (gun_box.py), from the
    user's pictures only (the first 146 exist only as whole-frame halves), cached apart."""
    if use_box:
        d, y, sections, boards = [], [], [], []
    else:
        z = np.load(LAB / "halves.npz")
        first = json.loads((LAB / "labels.json").read_text(encoding="utf-8"))["labels"]
        d = [z["left"] - z["right"]]
        y = [np.array([{"L": 1.0, "R": -1.0, "N": 0.0}[v] for v in first])]
        sections, boards = [""] * len(first), [""] * len(first)
    labels = user_labels()
    cache_file = LAB / ("user_halves_box.npz" if use_box else "user_halves.npz")
    cache = {k: v for k, v in np.load(cache_file).items()} if cache_file.exists() else {}
    todo = [k for k in labels if k not in cache and (LAB / "pictures" / f"{k}.jpg").exists()]
    if todo:
        from wrf import orientation

        for k, h in zip(todo, orientation.half_embeddings([LAB / "pictures" / f"{k}.jpg" for k in todo])):
            if h is not None:
                cache[k] = h[0] - h[1]
        np.savez(cache_file, **cache)
    keys = [k for k in labels if k in cache]
    if keys:
        d.append(np.stack([cache[k] for k in keys]))
        y.append(np.array([{"L": 1.0, "R": -1.0, "N": 0.0}[labels[k]["v"]] for k in keys]))
        for k in keys:
            s, b = where(labels[k].get("name", ""))
            sections.append(s)
            boards.append(b)
    return np.vstack(d), np.concatenate(y), sections, boards


def held_out_scores(d: np.ndarray, y: np.ndarray, folds: int = 5) -> np.ndarray:
    """Every picture scored by a model that never saw it."""
    order = np.random.default_rng(0).permutation(len(y))
    score = np.zeros(len(y))
    for f in range(folds):
        te = order[f::folds]
        tr = np.setdiff1d(order, te)
        score[te] = d[te] @ fit(d[tr], y[tr])
    return score


def stats(score: np.ndarray, y: np.ndarray, t: float) -> dict:
    clear, placed = y != 0, np.abs(score) >= t
    right = np.sign(score) == y
    n_clear, n_unclear = int(clear.sum()), int((~clear).sum())
    return {"clear": n_clear, "unclear": n_unclear, "accuracy_all": float(right[clear].mean()) if n_clear else 0.0,
            "placed": int(placed.sum()), "placed_clear": int((placed & clear).sum()), "placed_right": int((placed & clear & right).sum()),
            "placed_unclear": int((placed & ~clear).sum()), "no_side": int((~placed).sum()),
            "precision": float((placed & clear & right).sum() / max((placed & clear).sum(), 1)),  # of the CLEAR pictures given a side: how many are right
            "n_share": float((placed & ~clear).sum() / max(placed.sum(), 1))}  # of ALL pictures given a side: how many were really "no side"


def threshold_for(score: np.ndarray, y: np.ndarray, target: float, max_n_share: float = 1.0) -> float:
    """The smallest threshold at which the clear pictures given a side are right at least `target` of the time (and, when asked, at most `max_n_share` of the
    pictures given a side are "no side" pictures)."""
    for t in GRID:
        s = stats(score, y, t)
        if s["placed_clear"] >= 5 and s["precision"] >= target and s["n_share"] <= max_n_share:
            return t
    return GRID[-1]


def line(name: str, s: dict, t: float) -> str:
    return (f"  {name:<22} {s['clear'] + s['unclear']:>4} pictures ({s['clear']} clear, {s['unclear']} no-side): {s['accuracy_all']:.0%} right if every picture gets a side; "
            f"at |score| >= {t:.2f}: {s['placed']} get a side ({s['placed_right']} of the {s['placed_clear']} clear ones right = {s['precision']:.0%}; {s['placed_unclear']} were 'no side' pictures = {s['n_share']:.0%}), {s['no_side']} stay 'No side'")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--drop-section", default="")
    parser.add_argument("--drop-board", default="")
    parser.add_argument("--target", type=float, default=TARGET)
    parser.add_argument("--use-box", action="store_true", help="train on the gun's box (needs src/wrf/data/gun_box.onnx), and mark the model \"crop\"")
    args = parser.parse_args()
    if args.rollback:
        return rollback()
    folder = backup()
    print(f"backup of the labels file and the model: {folder}")
    if args.drop_section or args.drop_board:
        n = drop({s.strip().lower() for s in args.drop_section.split(",") if s.strip()}, {b.strip() for b in args.drop_board.split(",") if b.strip()})
        print(f"dropped {n} labels from {USER.name} (the backup has them)")
    if args.use_box:
        from wrf import gun_box, orientation

        if not gun_box.available():
            print("No gun-size detector (src/wrf/data/gun_box.onnx): train it first with tools/train_gun_box.py --write.")
            return 1
        orientation.CROP_FORCE = True
    d, y, sections, boards = embeddings(args.use_box)
    score = held_out_scores(d, y)
    close = np.array([s == CLOSEUPS for s in sections])
    t_whole = threshold_for(score[~close], y[~close], args.target)
    t_close = threshold_for(score[close], y[close], args.target, MAX_N_SHARE) if close.sum() >= 20 else t_whole
    print(f"held-out (5-fold) check, of the clear pictures given a side {args.target:.0%} must be right:")
    print(line("all pictures", stats(score, y, t_whole), t_whole))
    print(line("whole-gun (not close-up)", stats(score[~close], y[~close], t_whole), t_whole))
    if close.sum():
        print(line("close-ups", stats(score[close], y[close], t_close), t_close))
        print(line("close-ups at the whole-gun limit", stats(score[close], y[close], t_whole), t_whole))
    for name in sorted({s for s in sections if s} - {CLOSEUPS}):
        pick = np.array([s == name for s in sections])
        print(line(name, stats(score[pick], y[pick], t_whole), t_whole))
    w = fit(d, y)
    model = {"min_score": t_whole, "lambda": LAM, "trained_on": int((y != 0).sum()), "target": args.target, "w": [round(float(v), 5) for v in w]}
    if args.use_box:
        model["crop"] = True
    if t_close > t_whole:
        model["section_min"] = {CLOSEUPS: t_close}
    target_file = OUT_BOX if args.use_box else OUT
    target_file.write_text(json.dumps(model), encoding="utf-8", newline="\n")
    print(f"wrote {target_file} ({model['trained_on']} labelled pictures plus their mirrors; min_score {t_whole}" + (f", close-ups {t_close}" if t_close > t_whole else "") + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
