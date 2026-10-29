"""DEVELOPER-ONLY (R6): label which way the muzzle points, for training the side classifier (tools/train_side_model.py).

    python tools/label_sides.py [FOLDER ...]     # default: your output folder (Documents\\WeaponReferenceFinder\\output)

One picture at a time, full window. Keys:   Left = muzzle left     Right = muzzle right     Down = no side / unclear
                                           Backspace = undo the last label     Esc = save and quit
Every label is saved at once to tools/side_labels/user_labels.json (a picture is identified by its file content, so a renamed or re-made board never asks twice) and a
copy of the picture (at most 800 px) goes to tools/side_labels/pictures/ so training still works after the board is deleted. Pictures already labelled are skipped.
"Muzzle left" = the gun points to the left of the picture (you see the gun's LEFT side); "muzzle right" = you see its RIGHT side. Diagrams, patents, magazines and
orthographic sheets are not offered.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "tools" / "side_labels"
LABELS = LAB / "user_labels.json"
PICTURES = LAB / "pictures"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
SKIP_FOLDERS = {"diagrams", "patents", "magazines", "orthos", "accessories", "attachments", "cache"}
KEYS = {"Left": "L", "Right": "R", "Down": "N"}


def file_key(path: Path) -> str:
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()


def collect(folders: list[Path]) -> list[Path]:
    """Every board picture under the folders (not the folders in SKIP_FOLDERS), in a fixed random order so the boards are mixed."""
    found = sorted({p for f in folders for p in Path(f).rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES and not (SKIP_FOLDERS & {q.lower() for q in p.parts})})
    random.Random(7).shuffle(found)
    return found


class Store:
    """The labels file: {key: {"v": "L" | "R" | "N", "name": where it came from}}, in the order they were given (for undo)."""

    def __init__(self, path: Path = LABELS):
        self.path = path
        self.labels: dict[str, dict] = {}
        try:
            self.labels = json.loads(path.read_text(encoding="utf-8")).get("labels", {})
        except (OSError, ValueError):
            pass

    def has(self, key: str) -> bool:
        return key in self.labels

    def add(self, key: str, value: str, name: str = "") -> None:
        assert value in ("L", "R", "N")
        self.labels[key] = {"v": value, "name": name}
        self.save()

    def undo(self) -> str | None:
        if not self.labels:
            return None
        key = next(reversed(self.labels))
        del self.labels[key]
        self.save()
        return key

    def counts(self) -> dict[str, int]:
        return {v: sum(1 for e in self.labels.values() if e["v"] == v) for v in "LRN"}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"labels": self.labels}, indent=1), encoding="utf-8", newline="\n")


def keep_copy(path: Path, key: str, folder: Path = PICTURES) -> None:
    from PIL import Image

    folder.mkdir(parents=True, exist_ok=True)
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((800, 800))
        im.save(folder / f"{key}.jpg", quality=90)


def default_folder() -> Path:
    return Path.home() / "Documents" / "WeaponReferenceFinder" / "output"


def run(folders: list[Path]) -> int:
    import tkinter as tk

    from PIL import Image, ImageTk

    store = Store()
    todo = [p for p in collect(folders) if not store.has(file_key(p))]
    if not todo:
        print("Nothing to label: every picture in these folders is already labelled.")
        return 0
    root = tk.Tk()
    root.state("zoomed")
    canvas = tk.Canvas(root, bg="#222", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    state = {"i": 0, "photo": None, "history": []}

    def show() -> None:
        c = store.counts()
        done = len(store.labels)
        root.title(f"label_sides: {done} labelled (left {c['L']}, right {c['R']}, none {c['N']}), {len(todo) - state['i']} left   [Left / Right / Down, Backspace = undo, Esc = quit]")
        canvas.delete("all")
        while state["i"] < len(todo):
            try:
                im = Image.open(todo[state["i"]]).convert("RGB")
                break
            except Exception:
                state["i"] += 1
        else:
            canvas.create_text(40, 40, anchor="nw", fill="white", font=("Segoe UI", 20), text="All pictures labelled. Press Esc.")
            return
        w, h = max(canvas.winfo_width(), 200), max(canvas.winfo_height(), 200)
        im.thumbnail((w, h))
        state["photo"] = ImageTk.PhotoImage(im)
        canvas.create_image(w // 2, h // 2, image=state["photo"])
        canvas.create_text(10, 8, anchor="nw", fill="#ffd", font=("Segoe UI", 12), text="<- muzzle left      muzzle right ->      down = no side")

    def label(value: str) -> None:
        if state["i"] >= len(todo):
            return
        path = todo[state["i"]]
        key = file_key(path)
        try:
            keep_copy(path, key)
        except Exception:
            state["i"] += 1
            show()
            return
        store.add(key, value, str(path))
        state["history"].append(state["i"])
        state["i"] += 1
        show()

    def undo() -> None:
        if state["history"] and store.undo() is not None:
            state["i"] = state["history"].pop()
            show()

    for key, value in KEYS.items():
        root.bind(f"<{key}>", lambda e, v=value: label(v))
    root.bind("<BackSpace>", lambda e: undo())
    root.bind("<Escape>", lambda e: root.destroy())
    root.bind("<Configure>", lambda e: show() if e.widget is root else None)
    root.after(100, show)
    root.mainloop()
    print(f"saved {len(store.labels)} labels in {LABELS}")
    return 0


def main() -> int:
    folders = [Path(a) for a in sys.argv[1:]] or [default_folder()]
    missing = [f for f in folders if not f.is_dir()]
    if missing:
        print("Folder not found:", ", ".join(map(str, missing)))
        return 1
    return run(folders)


if __name__ == "__main__":
    raise SystemExit(main())
