"""DEVELOPER-ONLY (0.27): draw a box around the gun for the HARD pictures only, for training the gun-size detector (tools/train_gun_box.py). CLIP keeps the easy ones.

    python tools/label_boxes.py [FOLDER ...]     # default: your output folder (Documents\\WeaponReferenceFinder\\output)
    python tools/label_boxes.py --review-launchers   # the pictures of launcher boards (RPG-7 ...) and Magazines sections again, to fix
    python tools/label_boxes.py --list           # only count: how many hard pictures the boards hold, by reason

Offered (from the boards' own files: <board>_sources.csv joined with <board>_debug.csv, so the CLIP scores of the run are used, nothing is scored again):
    people      people are in the picture (action shots: main-person score 0.2 or more)
    small       the gun does not look like a whole gun filling the frame (whole-gun score under 0.5, not a close-up)
    closeup     close-ups and partial guns
    unclear     profiles whose muzzle direction was "unclear" (score under 0.5)
NOT offered: attachment boards (optics, suppressors ...) and the sections Attachments, Mounts, Mounted, Accessories; clean product shots and full side profiles (they are boxed automatically as full frame when the detector is trained; see `easy_items`).
A suggested box is already drawn (the detector's, once it exists; else the outline found on a plain background; else the whole frame for close-ups and a centred guess), so most
pictures need only Enter. Keys:
    Enter / Space = save the box shown (drag a new one first to change it)      F = the gun fills the frame      N = no gun in the picture
    Backspace = undo the last label      Esc = save and quit
The title bar counts: hard pictures labelled / target (HARD_TARGET), and how many are left. Every label is saved at once to tools/box_labels/user_labels.json (a picture is
identified by its file content) and a copy (at most 800 px) goes to tools/box_labels/pictures/. Panel boards keep only their .pur, so only boards with picture folders count.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from label_sides import SKIP_FOLDERS, default_folder, file_key, keep_copy  # noqa: E402  (the same picture copy as the side labelling)

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "tools" / "box_labels"
LABELS = LAB / "user_labels.json"
PICTURES = LAB / "pictures"
HARD_TARGET = 150  # hard pictures wanted (the number the training needs to give a trustworthy held-out check; see train_gun_box.py)
EASY_MAX = 150  # clean whole-gun pictures boxed automatically as full frame
FULL = [0.0, 0.0, 1.0, 1.0]
EASY_BOX = [0.02, 0.02, 0.98, 0.98]
UNCLEAR_BELOW = 0.5
NOT_GUN_SECTIONS = SKIP_FOLDERS | {"attachments", "mounts", "mounted", "accessories"}  # sections that hold attachments, not guns
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _f(row: dict, key: str) -> float:
    try:
        return float(row.get(key) or 0)
    except ValueError:
        return 0.0


def hard_reason(row: dict, section: str, label: str = "") -> str:
    """Why a board picture is hard for CLIP ("people", "small", "closeup", "unclear"), or "" when it is not. `row` is its debug.csv row (the scores of the run)."""
    from wrf import config

    if section == "closeups" or _f(row, "s_closeup") >= config.CLOSEUP_MIN:
        return "closeup"
    if _f(row, "s_main_person") >= 0.2 or str(row.get("s_action", "")).lower() == "true":
        return "people"
    unclear = "unclear" in label.lower() or label.lower() in ("other", "no-side", "no side")
    if section == "side" and (unclear or (str(row.get("s_side_read", "")).lower() == "true" and abs(_f(row, "s_side_score")) < UNCLEAR_BELOW)):
        return "unclear"
    if _f(row, "s_whole_gun") < config.WHOLE_GUN_MIN:
        return "small"
    return ""


def is_easy(row: dict, section: str, label: str = "") -> bool:
    """A clean whole-gun picture CLIP reads without trouble: side or ortho, the whole gun, nobody in it, not a close-up."""
    from wrf import config

    return (section in ("side", "orthos") and _f(row, "s_whole_gun") >= config.WHOLE_GUN_MIN + 0.3 and _f(row, "s_main_person") < 0.1
            and _f(row, "s_closeup") < 0.3 and not hard_reason(row, section, label))


def _newest(folder: Path, pattern: str) -> Path | None:
    found = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def board_rows(board: Path) -> list[tuple[Path, str, str, dict]]:
    """[(picture file, section, label, debug row)] of one board folder: its newest sources.csv joined to its newest debug.csv by picture address."""
    src, dbg = _newest(board, "*_sources.csv"), _newest(board, "*_debug.csv")
    if src is None or dbg is None:
        return []
    try:
        debug = {r["image_url"]: r for r in csv.DictReader(open(dbg, encoding="utf-8-sig", newline=""))}
        rows = list(csv.DictReader(open(src, encoding="utf-8-sig", newline="")))
    except (OSError, csv.Error, KeyError):
        return []
    out = []
    for r in rows:
        path = board / r.get("file", "")
        top = (r.get("file", "").split("/")[0] or "").lower()
        if path.suffix.lower() in IMAGE_SUFFIXES and path.is_file() and top not in NOT_GUN_SECTIONS and (r.get("section") or top).lower() not in NOT_GUN_SECTIONS and r.get("image_url") in debug:
            out.append((path, r.get("section") or top, r.get("label") or "", debug[r["image_url"]]))
    return out


def is_attachment_board(board: Path) -> bool:
    """A board of an attachment (Bravo4, UH-1, Steiner CQT, EOTech ...): the app reads the folder's name as a typed name and says whether it is an attachment."""
    try:
        from wrf import origin

        return bool(origin.lookup(board.name.replace("-", " ").replace("_", " ")).attachment)
    except Exception:
        return False


def boards_in(folders: list[Path]) -> list[Path]:
    """The gun boards under the folders (a folder with a *_sources.csv); attachment boards are left out."""
    seen: set[Path] = set()
    for f in folders:
        f = Path(f)
        for d in [f, *[p for p in f.rglob("*") if p.is_dir()]]:
            if next(d.glob("*_sources.csv"), None) is not None:
                seen.add(d)
    return sorted(b for b in seen if not is_attachment_board(b))


def hard_pictures(folders: list[Path], seed: int = 7) -> list[tuple[Path, str]]:
    """[(picture, reason)] of every hard picture of the boards, mixed in a fixed random order (one reason does not come in a block)."""
    out = [(p, why) for b in boards_in(folders) for p, section, label, row in board_rows(b) if (why := hard_reason(row, section, label))]
    random.Random(seed).shuffle(out)
    return out


def easy_pictures(folders: list[Path], limit: int = EASY_MAX, seed: int = 7) -> list[Path]:
    out = [p for b in boards_in(folders) for p, section, label, row in board_rows(b) if is_easy(row, section, label)]
    random.Random(seed).shuffle(out)
    return out[:limit]


def make_easy(folders: list[Path], limit: int = EASY_MAX) -> int:
    """Copy the clean whole-gun pictures into tools/box_labels/pictures and list them in easy.json as full-frame boxes (never mixed with the hand-drawn labels). Returns how many."""
    done = {}
    try:
        done = json.loads((LAB / "easy.json").read_text(encoding="utf-8")).get("labels", {})
    except (OSError, ValueError):
        pass
    for p in easy_pictures(folders, limit):
        if len(done) >= limit:
            break
        key = file_key(p)
        if key not in done:
            try:
                keep_copy(p, key, PICTURES)
            except Exception:
                continue
            done[key] = {"v": "B", "box": EASY_BOX, "auto": True, "name": str(p)}
    LAB.mkdir(parents=True, exist_ok=True)
    (LAB / "easy.json").write_text(json.dumps({"labels": done}, indent=1), encoding="utf-8", newline="\n")
    return len(done)


def suggest_box(path: Path, reason: str) -> tuple[list[float], str]:
    """(a box to start from, where it came from): the detector once it exists, the outline on a plain background, the whole frame for a close-up, else a centred guess."""
    from PIL import Image

    try:
        from wrf import gun_box

        if gun_box.available():
            with Image.open(path) as im:
                b = gun_box.detect_image(im.convert("RGB"))
            if b:
                return [round(b.x0, 4), round(b.y0, 4), round(b.x1, 4), round(b.y1, 4)], "detector"
    except Exception:
        pass
    if reason == "closeup":
        return list(FULL), "close-up: whole frame"
    try:
        import numpy as np

        from wrf import orientation

        mask, _ = orientation.silhouette(path)
        if mask is not None:
            ys, xs = np.where(mask > 0)
            h, w = mask.shape
            return [round(xs.min() / w, 4), round(ys.min() / h, 4), round((xs.max() + 1) / w, 4), round((ys.max() + 1) / h, 4)], "outline"
    except Exception:
        pass
    return [0.2, 0.35, 0.8, 0.65], "guess"


def to_fractions(box: tuple[float, float, float, float], left: float, top: float, width: float, height: float) -> list[float] | None:
    """A box dragged on the canvas -> [x0, y0, x1, y1] as fractions of the picture shown at (left, top, width, height). Cut to the picture; None when it is under 2 % wide or high."""
    x0, y0, x1, y1 = box
    fx = sorted(min(1.0, max(0.0, (v - left) / width)) for v in (x0, x1))
    fy = sorted(min(1.0, max(0.0, (v - top) / height)) for v in (y0, y1))
    if fx[1] - fx[0] < 0.02 or fy[1] - fy[0] < 0.02:
        return None
    return [round(fx[0], 4), round(fy[0], 4), round(fx[1], 4), round(fy[1], 4)]


class Store:
    """The labels file: {key: {"v": "B" (a box) | "N" (no gun), "box": [x0, y0, x1, y1] or null, "why": the reason it was offered, "name": where it came from}}, in the order given (undo)."""

    def __init__(self, path: Path = LABELS):
        self.path = path
        self.labels: dict[str, dict] = {}
        try:
            self.labels = json.loads(path.read_text(encoding="utf-8")).get("labels", {})
        except (OSError, ValueError):
            pass

    def has(self, key: str) -> bool:
        return key in self.labels

    def add(self, key: str, box: list[float] | None, name: str = "", why: str = "") -> None:
        self.labels[key] = {"v": "B" if box else "N", "box": box, "why": why, "name": name}
        self.save()

    def undo(self) -> str | None:
        if not self.labels:
            return None
        key = next(reversed(self.labels))
        del self.labels[key]
        self.save()
        return key

    def counts(self) -> dict[str, int]:
        return {v: sum(1 for e in self.labels.values() if e["v"] == v) for v in "BN"}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"labels": self.labels}, indent=1), encoding="utf-8", newline="\n")


def board_of(name: str) -> tuple[str, str]:
    """(the board's folder name, the section) of a label's original path (.../output/<board>/[extra/]<section>/file)."""
    parts = name.replace(chr(92), "/").split("/")
    if "output" in parts:
        rest = parts[parts.index("output") + 1:]
        return (rest[0] if rest else "", next((s for s in rest[1:-1] if s != "extra"), ""))
    return (parts[-3] if len(parts) > 2 else "", parts[-2] if len(parts) > 1 else "")


def launcher_labels(store: "Store") -> list[tuple[str, dict]]:
    """[(key, label)] of the labelled pictures from a launcher board (RPG-7, RShG-2 ...: a tube weapon, its rockets and grenades look like guns) or from a Magazines section."""
    from wrf import rivals

    out = []
    for key, v in store.labels.items():
        board, section = board_of(v.get("name", ""))
        if section.lower() == "magazines" or (board and rivals.is_tube_weapon(board.replace("-", " ").replace("_", " "))):
            out.append((key, v))
    return out


def count_by_reason(folders: list[Path]) -> dict[str, int]:
    out: dict[str, int] = {}
    for _, why in hard_pictures(folders):
        out[why] = out.get(why, 0) + 1
    return out


def run(folders: list[Path], review: bool = False) -> int:
    import tkinter as tk

    from PIL import Image, ImageTk

    store = Store()
    if review:  # the launcher / Magazines pictures labelled before, again: the old box is the suggestion
        todo = [(PICTURES / f"{k}.jpg", "review: " + ("rocket alone = N, launcher with the rocket = box all of it"), k, v.get("box")) for k, v in launcher_labels(store)]
        print(f"{len(todo)} launcher / Magazines pictures to look at again. A loose rocket or round alone = N; a launcher with its rocket loaded = the whole launcher including the rocket.")
    else:
        todo = [(p, why, None, None) for p, why in hard_pictures(folders) if not store.has(file_key(p))]
        made = make_easy(folders)
        print(f"{len(todo)} hard pictures to go ({len(store.labels)} done; target {HARD_TARGET}); {made} clean whole-gun pictures boxed automatically.")
    if not todo:
        print("Nothing to label.")
        return 0
    root = tk.Tk()
    root.state("zoomed")
    canvas = tk.Canvas(root, bg="#222", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    state: dict = {"i": 0, "photo": None, "place": (0, 0, 1, 1), "drag": None, "box": None, "history": [], "why": "", "from": ""}

    def draw() -> None:
        canvas.delete("box")
        left, top, w, h = state["place"]
        if state["drag"]:
            x0, y0, x1, y1 = state["drag"]
        elif state["box"]:
            b = state["box"]
            x0, y0, x1, y1 = left + b[0] * w, top + b[1] * h, left + b[2] * w, top + b[3] * h
        else:
            return
        canvas.create_rectangle(x0, y0, x1, y1, outline="#4f4", width=3, tags="box")

    def show() -> None:
        c = store.counts()
        root.title(f"label_boxes: {len(store.labels)} / {HARD_TARGET} hard pictures labelled (boxes {c['B']}, no gun {c['N']}), {len(todo) - state['i']} left   "
                   "[Enter = save the box, drag = change it, F = fills the frame, N = no gun, Backspace = undo, Esc = quit]")
        canvas.delete("all")
        state["drag"] = None
        while state["i"] < len(todo):
            try:
                im = Image.open(todo[state["i"]][0]).convert("RGB")
                break
            except Exception:
                state["i"] += 1
        else:
            canvas.create_text(40, 40, anchor="nw", fill="white", font=("Segoe UI", 20), text="All hard pictures labelled. Press Esc.")
            return
        path, state["why"], _key, old = todo[state["i"]]
        state["box"], state["from"] = (old, "your earlier box") if old else suggest_box(path, state["why"])
        w, h = max(canvas.winfo_width(), 200), max(canvas.winfo_height(), 200)
        im.thumbnail((w, h))
        state["photo"] = ImageTk.PhotoImage(im)
        left, top = (w - im.width) // 2, (h - im.height) // 2
        state["place"] = (left, top, im.width, im.height)
        canvas.create_image(left, top, anchor="nw", image=state["photo"])
        canvas.create_text(10, 8, anchor="nw", fill="#ffd", font=("Segoe UI", 12),
                           text=f"{state['why']} - suggested box ({state['from']}): Enter = keep it, drag = change it, F = fills the frame, N = no gun")
        draw()

    def press(e) -> None:
        state["drag"] = (e.x, e.y, e.x, e.y)

    def move(e) -> None:
        if state["drag"]:
            state["drag"] = (state["drag"][0], state["drag"][1], e.x, e.y)
            draw()

    def release(e) -> None:
        move(e)
        if state["drag"]:
            box = to_fractions(state["drag"], *state["place"])
            state["drag"] = None
            if box:
                state["box"] = box
            draw()

    def save(box: list[float] | None) -> None:
        if state["i"] >= len(todo):
            return
        path, _why, known, _old = todo[state["i"]]
        key = known or file_key(path)
        if known is None:
            try:
                keep_copy(path, key, PICTURES)
            except Exception:
                state["i"] += 1
                show()
                return
        old = store.labels.get(key, {})
        store.add(key, box, old.get("name") or str(path), old.get("why") or state["why"])
        state["history"].append(state["i"])
        state["i"] += 1
        show()

    def undo(_e=None) -> None:
        if store.undo() is not None and state["history"]:
            state["i"] = state["history"].pop()
            show()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", move)
    canvas.bind("<ButtonRelease-1>", release)
    for key in ("<Return>", "<space>"):
        root.bind(key, lambda _e: save(state["box"]))
    for key in ("<f>", "<F>"):
        root.bind(key, lambda _e: save(list(FULL)))
    for key in ("<n>", "<N>", "<Down>"):
        root.bind(key, lambda _e: save(None))
    root.bind("<BackSpace>", undo)
    root.bind("<Escape>", lambda _e: root.destroy())
    root.after(200, show)
    root.mainloop()
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    listing = "--list" in argv
    review = "--review-launchers" in argv
    paths = [Path(a) for a in argv if not a.startswith("--")] or [default_folder()]
    if listing:
        counts = count_by_reason(paths)
        print(f"hard pictures: {sum(counts.values())} {counts}; clean whole-gun pictures: {len(easy_pictures(paths))}; target {HARD_TARGET}")
        sys.exit(0)
    sys.exit(run(paths, review))
