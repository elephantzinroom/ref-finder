"""The gun-size detector (0.27): decoding, the crop, the action-shot rule with and without it, the labelling tool's helpers, the training tool's mechanics."""

import json

import numpy as np
import pytest
from PIL import Image

from wrf import action_shots, config, gun_box
from wrf.models import Candidate, ImageRecord


def answer(cx=3, cy=4, ox=0.5, oy=0.5, w=0.6, h=0.2, logit=3.0):
    """A model answer with one strong cell: the gun centre in cell (cx, cy), box w x h of the frame."""
    o = np.full((1, 5, gun_box.GRID, gun_box.GRID), -8.0, dtype=np.float32)
    o[0, 0, cy, cx] = logit
    inv = lambda p: float(np.log(p / (1 - p)))  # noqa: E731
    o[0, 1, cy, cx], o[0, 2, cy, cx], o[0, 3, cy, cx], o[0, 4, cy, cx] = inv(ox), inv(oy), inv(w), inv(h)
    return o


def test_the_answer_becomes_a_box_in_fractions_of_the_frame():
    b = gun_box.decode(answer(), 0.35)
    assert b is not None and abs((b.x0 + b.x1) / 2 - 3.5 / 8) < 1e-3 and abs((b.y0 + b.y1) / 2 - 4.5 / 8) < 1e-3
    assert abs(b.x1 - b.x0 - 0.6) < 1e-3 and abs(b.area - 0.12) < 1e-3
    assert gun_box.decode(answer(logit=-3.0), 0.35) is None  # no cell is sure enough: no gun


def test_the_crop_keeps_the_gun_and_leaves_tiny_boxes_alone():
    im = Image.new("RGB", (400, 200))
    b = gun_box.Box(0.25, 0.25, 0.75, 0.75, 0.9)
    cut = gun_box.crop(im, b)
    assert 200 <= cut.size[0] <= 240 and 100 <= cut.size[1] <= 120
    assert gun_box.crop(im, gun_box.Box(0.5, 0.5, 0.52, 0.52, 0.9)) is im and gun_box.crop(im, None) is im
    assert gun_box.iou(b, b) == 1.0 and gun_box.iou(b, gun_box.Box(0.8, 0.8, 0.9, 0.9, 1)) == 0.0


def record(main_person, closeup=0.0, whole=0.0):
    r = ImageRecord(Candidate("http://x/a.jpg", None, "x", None, None, "t"), path=None)
    r.scores.main_person, r.scores.closeup, r.scores.whole_gun = main_person, closeup, whole
    return r


def test_the_action_rule_is_the_clip_rule_until_a_box_is_there():
    strong, weak = record(config.ACTION_PERSON_MIN + 0.1), record(config.ACTION_PERSON_MIN * 0.6)
    assert action_shots.is_action(strong) and not action_shots.is_action(weak)
    tiny = gun_box.Box(0.4, 0.4, 0.5, 0.5, 0.9)  # 1 % of the frame
    assert action_shots.is_action(weak, tiny)  # people only half as clear, but the gun is tiny
    assert not action_shots.is_action(record(0.0), tiny)  # nobody in the picture
    big = gun_box.Box(0.05, 0.1, 0.95, 0.9, 0.9)  # most of the frame
    assert not action_shots.is_action(strong, big)  # the gun is the subject
    middle = gun_box.Box(0.2, 0.2, 0.7, 0.55, 0.9)  # 17 %: CLIP decides
    assert action_shots.is_action(strong, middle) and not action_shots.is_action(weak, middle)


def test_without_a_model_file_nothing_changes(monkeypatch):
    monkeypatch.setattr(gun_box, "_session", lambda: None)
    assert not gun_box.available() and gun_box.detect([]) == []
    r = record(config.ACTION_PERSON_MIN + 0.1)
    assert action_shots.mark([r]) == 1 and r.scores.gun_area == -1.0


def test_labelling_helpers(tmp_path):
    import sys

    sys.path.insert(0, "tools")
    import label_boxes

    assert label_boxes.to_fractions((120, 80, 20, 40), left=20, top=40, width=200, height=100) == [0.0, 0.0, 0.5, 0.4]  # dragged backwards, cut to the picture
    assert label_boxes.to_fractions((50, 50, 51, 90), 0, 0, 200, 100) is None  # a click, not a box
    store = label_boxes.Store(tmp_path / "l.json")
    store.add("a", [0.1, 0.1, 0.5, 0.5], "x")
    store.add("b", None, "y")
    assert store.counts() == {"B": 1, "N": 1} and label_boxes.Store(tmp_path / "l.json").has("a")
    assert store.undo() == "b" and not store.has("b")
    assert json.loads((tmp_path / "l.json").read_text())["labels"]["a"]["v"] == "B"


def test_the_training_tool_learns_drawn_rectangles_and_exports_a_matching_onnx(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("torchvision")
    import random
    import sys

    sys.path.insert(0, "tools")
    import train_gun_box as t

    items = t.make_synthetic(48, tmp_path)
    random.Random(0).shuffle(items)
    model, torch = t.train(items[:40], 6, 0, pretrained=False, log=lambda *_: None)
    numbers = t.evaluate(t.predict(model, torch, items[40:]), items[40:])
    assert set(numbers) >= {"presence_acc", "mean_iou", "small_call_acc", "min_score"}
    out = tmp_path / "m" / "gun_box.onnx"
    t.export(model, torch, out)
    assert t.check_export(model, torch, out) < 500  # ms a picture; the file matches the torch model (asserted inside)
    assert out.stat().st_size < 12_000_000


def test_the_muzzle_direction_reads_the_box_only_when_the_model_was_trained_that_way(monkeypatch, tmp_path):
    from wrf import orientation

    monkeypatch.setenv("WRF_FLAGS", "gun_detector")
    monkeypatch.setattr(gun_box, "_session", lambda: object())
    monkeypatch.setattr(orientation, "CROP_FORCE", None)
    monkeypatch.setattr(orientation, "MODEL_BOX", tmp_path / "nope.json")
    assert not orientation.crop_on()  # no box-trained side model yet: whole frames
    (tmp_path / "box.json").write_text('{"w": [0.0], "crop": true}')
    monkeypatch.setattr(orientation, "MODEL_BOX", tmp_path / "box.json")
    assert orientation.crop_on() and orientation._file().endswith("box.json")
    monkeypatch.setattr(gun_box, "_session", lambda: None)
    assert not orientation.crop_on()  # no detector file: the whole frame, whatever the model says


def test_only_hard_pictures_are_offered_and_clean_ones_become_easy_cases():
    import sys

    sys.path.insert(0, "tools")
    import label_boxes as lb

    row = lambda **k: {"s_main_person": 0, "s_closeup": 0, "s_whole_gun": 0.95, "s_side_read": "True", "s_side_score": 1.5, "s_action": "False", **k}  # noqa: E731
    assert lb.hard_reason(row(), "side") == "" and lb.is_easy(row(), "side")  # a clean full profile: not offered
    assert lb.hard_reason(row(s_main_person=0.4), "angles") == "people" and not lb.is_easy(row(s_main_person=0.4), "side")
    assert lb.hard_reason(row(s_closeup=0.9), "angles") == "closeup" and lb.hard_reason(row(), "closeups") == "closeup"
    assert lb.hard_reason(row(s_side_score=0.2), "side") == "unclear" and lb.hard_reason(row(), "side", "unclear") == "unclear"
    assert lb.hard_reason(row(s_whole_gun=0.2), "angles") == "small"


def test_attachment_boards_and_sections_are_not_offered():
    import sys
    from pathlib import Path

    sys.path.insert(0, "tools")
    import label_boxes as lb

    assert lb.is_attachment_board(Path("sig-bravo4")) and lb.is_attachment_board(Path("steiner-cqt"))
    assert not lb.is_attachment_board(Path("aa-12"))
    assert {"attachments", "mounts", "mounted"} <= lb.NOT_GUN_SECTIONS


def test_with_the_flag_off_the_detector_is_never_used_even_when_its_model_loads(monkeypatch, tmp_path):
    from wrf import orientation

    monkeypatch.delenv("WRF_FLAGS", raising=False)
    monkeypatch.setattr(gun_box, "_session", lambda: object())
    monkeypatch.setattr(orientation, "CROP_FORCE", None)
    (tmp_path / "box.json").write_text('{"w": [0.0]}')
    monkeypatch.setattr(orientation, "MODEL_BOX", tmp_path / "box.json")
    assert not gun_box.available() and not orientation.crop_on() and orientation._file() == str(orientation.MODEL)  # data/sources.json: gun_detector is off
    r = record(config.ACTION_PERSON_MIN + 0.1)
    assert action_shots.mark([r]) == 1 and r.scores.gun_area == -1.0  # the CLIP rule of 0.26.x, nothing measured
    monkeypatch.setenv("WRF_FLAGS", "gun_detector")
    assert gun_box.available() and orientation.crop_on()
    monkeypatch.setenv("WRF_FLAGS", "gun_detector,-gun_detector")
    assert not gun_box.available()
