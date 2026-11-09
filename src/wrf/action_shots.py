"""Action shots (0.24.2): people using the gun, the gun small in the frame. Good reference, but often dark, so they ride on the "small pictures" filter (now "Small pictures and action shots"):

  * filter ON (the default): action shots go to the extra folder, like small pictures;
  * filter OFF (allowed): they go on the board at the END of Other angles - never in Side, Orthos or Disassembled;
  * too dark (mean grey level under config.DARK_MEAN): the extra folder, even with the filter off.
Detection: people are the main subject of the picture (scores.main_person, CLIP) and it is not a close-up. The app has no gun detector, so "the gun covers under about 15 % of the
frame" is read from that: when people are the main subject the gun cannot be. A close-up held in hands has the gun as its subject (a close-up score) and is NOT an action shot."""

from __future__ import annotations

from pathlib import Path

from wrf import config, gun_box
from wrf.models import ImageRecord

KEEP_IN = ("diagrams", "patents", "attachments", "accessories", "magazines", "mounts", "mounted", "markings")  # sections that are never touched


def is_action(r: ImageRecord, box: gun_box.Box | None = None) -> bool:
    """The CLIP rule; with the gun-size detector (data/gun_box.onnx, 0.27) and a box: a gun covering a third of the frame or more is never an action shot, and a gun under 15 % of it
    is one when people are even half as clearly the subject as the CLIP rule asks. Between the two the CLIP rule decides."""
    s = r.scores
    clip = s.main_person >= config.ACTION_PERSON_MIN and s.closeup < config.CLOSEUP_MIN and s.whole_gun < config.WHOLE_GUN_MIN + 0.4  # (a whole gun alone in the frame is not an action shot)
    if box is None:
        return clip
    if box.area >= gun_box.NOT_ACTION_GUN_MIN:
        return False
    if box.area < gun_box.ACTION_GUN_MAX:
        return s.main_person >= config.ACTION_PERSON_MIN / 2 and s.closeup < config.CLOSEUP_MIN
    return clip


def mark(records: list[ImageRecord]) -> int:
    """Set scores.action / scores.dark; returns how many action shots."""
    n = 0
    boxes: dict[int, gun_box.Box | None] = {}
    if gun_box.available():  # (0.27) the gun-size detector, when its file is there
        idx = [i for i, r in enumerate(records) if r.path]
        boxes = dict(zip(idx, gun_box.detect([Path(records[i].path) for i in idx])))
    for i, r in enumerate(records):
        r.scores.gun_area = boxes[i].area if boxes.get(i) else -1.0  # (-1: no detector, or no gun found)
        r.scores.action = is_action(r, boxes.get(i))
        r.scores.dark = r.scores.action and r.scores.brightness < config.DARK_MEAN
        n += r.scores.action
    return n


def place(board: dict[str, list[ImageRecord]], allowed: bool) -> tuple[dict[str, list[ImageRecord]], dict[str, list[ImageRecord]]]:
    """(the board with the action shots moved, {section: [action shots for the extra folder]}). `allowed`: the small-pictures filter is off."""
    out: dict[str, list[ImageRecord]] = {}
    taken: list[ImageRecord] = []
    for name, recs in board.items():
        if name in KEEP_IN or name == "angles":
            out[name] = list(recs)
            if name == "angles":
                taken += [r for r in recs if r.scores.action]
                out[name] = [r for r in recs if not r.scores.action]
            continue
        keep = [r for r in recs if not r.scores.action]
        taken += [r for r in recs if r.scores.action]
        out[name] = keep
    extra: dict[str, list[ImageRecord]] = {}
    for r in taken:
        if allowed and not r.scores.dark:
            out.setdefault("angles", []).append(r)  # (the END of Other angles)
        else:
            extra.setdefault("angles", []).append(r)
    return out, extra


COMMONS_TAG = "commons-api"  # the source tag of pictures found through a Commons CATEGORY (api_sources.TAGS): the category confirms the gun


def drop_not_commons(board: dict[str, list[ImageRecord]]) -> int:
    """(0.24.4) Flag `action_shots_commons_only` (default OFF): action shots stay only when they come from a Wikimedia Commons category; the others leave the board. Returns how many."""
    n = 0
    for name, recs in board.items():
        if name in KEEP_IN:
            continue
        keep = [r for r in recs if not (r.scores.action and getattr(r.candidate, "provider", "") != COMMONS_TAG)]
        n += len(recs) - len(keep)
        board[name] = keep
    return n
