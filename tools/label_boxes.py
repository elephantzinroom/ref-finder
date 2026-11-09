"""DEVELOPER-ONLY (0.27): draw a box around the gun, for training the gun-size detector (tools/train_gun_box.py).

    python tools/label_boxes.py [FOLDER ...]     # default: your output folder (Documents\\WeaponReferenceFinder\\output)

One picture at a time, full window. Drag with the left mouse button to draw a box around THE GUN (the whole gun, muzzle to stock; if there are several, the main one).
    Enter or Space = save the box        N or Down = no gun in this picture        Backspace = undo the last label        Esc = save and quit
Draw again to replace a box before saving. Every label is saved at once to tools/box_labels/user_labels.json (a picture is identified by its file content, so a renamed or
re-made board never asks twice) and a copy of the picture (at most 800 px) goes to tools/box_labels/pictures/, so training still works after the board is deleted.
Diagrams, patents, magazines and orthographic sheets are not offered. Aim for about 300 pictures; people-with-gun action shots and plain product photos are both needed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from label_sides import collect, default_folder, file_key, keep_copy  # noqa: E402  (the same picture selection and copy as the side labelling)

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "tools" / "box_labels"
LABELS = LAB / "user_labels.json"
PICTURES = LAB / "pictures"


def to_fractions(box: tuple[float, float, float, float], left: float, top: float, width: float, height: float) -> list[float] | None:
    """A box dragged on the canvas -> [x0, y0, x1, y1] as fractions of the picture shown at (left, top, width, height). Cut to the picture; None when it is under 2 % wide or high."""
    x0, y0, x1, y1 = box
    fx = sorted(min(1.0, max(0.0, (v - left) / width)) for v in (x0, x1))
    fy = sorted(min(1.0, max(0.0, (v - top) / height)) for v in (y0, y1))
    if fx[1] - fx[0] < 0.02 or fy[1] - fy[0] < 0.02:
        return None
    return [round(fx[0], 4), round(fy[0], 4), round(fx[1], 4), round(fy[1], 4)]


class Store:
    """The labels file: {key: {"v": "B" (a box) | "N" (no gun), "box": [x0, y0, x1, y1] or null, "name": where it came from}}, in the order they were given (for undo)."""

    def __init__(self, path: Path = LABELS):
        self.path = path
        self.labels: dict[str, dict] = {}
        try:
            self.labels = json.loads(path.read_text(encoding="utf-8")).get("labels", {})
        except (OSError, ValueError):
            pass

    def has(self, key: str) -> bool:
        return key in self.labels

    def add(self, key: str, box: list[float] | None, name: str = "") -> None:
        self.labels[key] = {"v": "B" if box else "N", "box": box, "name": name}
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
    canvas = tk.Canvas(root, bg="#222", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    state: dict = {"i": 0, "photo": None, "place": (0, 0, 1, 1), "drag": None, "box": None, "history": []}

    def show() -> None:
        c = store.counts()
        root.title(f"label_boxes: {len(store.labels)} labelled (boxes {c['B']}, no gun {c['N']}), {len(todo) - state['i']} left   "
                   "[drag = box, Enter = save, N = no gun, Backspace = undo, Esc = quit]")
        canvas.delete("all")
        state["box"] = state["drag"] = None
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
        left, top = (w - im.width) // 2, (h - im.height) // 2
        state["place"] = (left, top, im.width, im.height)
        canvas.create_image(left, top, anchor="nw", image=state["photo"])
        canvas.create_text(10, 8, anchor="nw", fill="#ffd", font=("Segoe UI", 12), text="drag a box around the gun - Enter saves - N = no gun")

    def draw() -> None:
        canvas.delete("box")
        if state["drag"]:
            x0, y0, x1, y1 = state["drag"]
            canvas.create_rectangle(x0, y0, x1, y1, outline="#4f4", width=3, tags="box")

    def press(e) -> None:
        state["drag"] = (e.x, e.y, e.x, e.y)

    def move(e) -> None:
        if state["drag"]:
            state["drag"] = (state["drag"][0], state["drag"][1], e.x, e.y)
            draw()

    def release(e) -> None:
        move(e)
        if state["drag"]:
            state["box"] = to_fractions(state["drag"], *state["place"])
            if state["box"] is None:
                state["drag"] = None
                draw()

    def save(box: list[float] | None) -> None:
        if state["i"] >= len(todo):
            return
        path = todo[state["i"]]
        key = file_key(path)
        try:
            keep_copy(path, key, PICTURES)
        except Exception:
            state["i"] += 1
            show()
            return
        store.add(key, box, str(path))
        state["history"].append(state["i"])
        state["i"] += 1
        show()

    def accept(_e=None) -> None:
        if state["box"]:
            save(state["box"])

    def undo(_e=None) -> None:
        if store.undo() is not None and state["history"]:
            state["i"] = state["history"].pop()
            show()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", move)
    canvas.bind("<ButtonRelease-1>", release)
    for key in ("<Return>", "<space>"):
        root.bind(key, accept)
    for key in ("<n>", "<N>", "<Down>"):
        root.bind(key, lambda _e: save(None))
    root.bind("<BackSpace>", undo)
    root.bind("<Escape>", lambda _e: root.destroy())
    root.after(200, show)
    root.mainloop()
    return 0


if __name__ == "__main__":
    args = [Path(a) for a in sys.argv[1:]] or [default_folder()]
    sys.exit(run(args))
