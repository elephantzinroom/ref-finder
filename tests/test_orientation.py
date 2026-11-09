"""R6: which way a gun points: muzzle RIGHT = the gun's RIGHT side, muzzle LEFT = its LEFT side; a classifier on the CLIP halves of the picture; rows in every section."""

import json

import numpy as np
from PIL import Image

from wrf import orientation, pipeline_end, pur
from wrf.models import Candidate, ImageRecord, Placement


def rec(tmp_path, n, title="AR-15", section="side"):
    path = tmp_path / f"{n}.png"
    Image.new("RGB", (400, 200), "white").save(path)
    r = ImageRecord(Candidate(f"u/{n}", f"https://p/{n}", "p", None, None, "t", title=title), width=400, height=200, path=path)
    r.placement = Placement(section, n, 0.5)
    return r


def test_the_convention_is_muzzle_right_equals_the_right_side():
    assert orientation.TEXT["right"] == "Right side" and orientation.TEXT["left"] == "Left side" and orientation.TEXT["other"] == "Side (direction unclear)"
    assert orientation.LABELS == ("left", "right", "other", "left_hand")  # the order: muzzle left first, then muzzle right, then no clear side
    assert orientation.result_for(0.9).label == "left" and "muzzle left" in orientation.result_for(0.9).why  # score > 0: the muzzle points left
    minimum = orientation.model()[1]
    assert orientation.result_for(-0.9).label == "right" and orientation.result_for(0.01).label == "other" and orientation.result_for(-(minimum - 0.01)).label == "other"


def test_the_shipped_model_is_there_and_a_mirrored_picture_gets_the_opposite_score(monkeypatch, tmp_path):
    w, minimum = orientation.model()
    assert w is not None and w.shape == (512,) and minimum == json.loads(orientation.MODEL.read_text(encoding="utf-8"))["min_score"]
    data = json.loads(orientation.MODEL.read_text(encoding="utf-8"))
    assert data["trained_on"] >= 100
    rng = np.random.default_rng(0)
    left, right = rng.normal(size=512).astype(np.float32), rng.normal(size=512).astype(np.float32)
    seen = []

    def fake_encode(paths):
        seen.append(paths)
        return np.stack([left if p.endswith("l.jpg") else right for p in paths])

    from wrf import classify

    monkeypatch.setattr(classify, "encode_images", fake_encode)
    path = tmp_path / "a.png"
    Image.new("RGB", (400, 200), "white").save(path)
    s = orientation.scores_for([path])[0]
    assert s == float((left - right) @ w) and len(seen[0]) == 2  # two crops, one CLIP pass
    monkeypatch.setattr(classify, "encode_images", lambda paths: np.stack([right if p.endswith("l.jpg") else left for p in paths]))  # the mirrored picture: halves swapped
    assert orientation.scores_for([path])[0] == -s


def test_left_hand_models_and_missing_files_are_tagged_not_read(tmp_path):
    lh = rec(tmp_path, 1, "Left-handed AR-15")
    none = rec(tmp_path, 2)
    none.path = None
    res = orientation.label_records([lh, none], asked_left=False)
    assert [r.label for r in res] == ["left_hand", "other"]
    assert orientation.label_records([lh], asked_left=True)[0].label != "left_hand"  # the search asked for left-hand models: read like any other


def test_the_board_gets_rows_in_the_sections_that_have_a_side_and_none_where_nothing_is_decided(monkeypatch, tmp_path):
    scores = {"s1": -0.8, "s2": 0.7, "s3": 0.05, "s4": -0.6, "a1": 0.9, "a2": 0.8, "c1": 0.01, "c2": 0.02}
    monkeypatch.setattr(orientation, "scores_for", lambda paths: [scores[p.stem] for p in paths])
    side = [rec(tmp_path, "s3"), rec(tmp_path, "s2"), rec(tmp_path, "s1"), rec(tmp_path, "s4")]
    angles = [rec(tmp_path, "a1", section="angles"), rec(tmp_path, "a2", section="angles")]
    closeups = [rec(tmp_path, "c1", section="closeups"), rec(tmp_path, "c2", section="closeups")]
    board = {"side": side, "angles": angles, "closeups": closeups, "orthos": [rec(tmp_path, "o1", section="orthos")], "wear": []}
    assert pipeline_end.orient_board(board, (), False) == 5
    assert [r.candidate.image_url[2:] for r in board["side"]] == ["s2", "s1", "s4", "s3"]  # left (muzzle left), right (muzzle right), then the one whose direction is unclear; ranks 1..4
    assert [r.placement.rank for r in board["side"]] == [1, 2, 3, 4] and [r.placement.label for r in board["side"]] == ["side:left", "side:right", "side:right", "side:other"]  # (s3 scores 0.05: under 0.5, the direction is not stated)
    assert [r.placement.label for r in board["angles"]] == ["side:left", "side:left"]
    assert all(r.placement.label == "" and r.scores.orient == "" for r in board["closeups"])  # nothing decided: no rows, the pictures stay as they were
    assert board["orthos"][0].scores.orient == ""  # Front, rear, top are not split
    images, labels, _ = pur.layout(board)
    heads = [lb.text for lb in labels if "side" in lb.text.lower()]
    assert heads == ["Side profiles (4)", "Left side (1)", "Right side (2)", "Side (direction unclear) (1)"]  # the only side sub-headings; Other angles has none


def test_wear_keeps_its_condition_rows_in_a_condition_search(monkeypatch, tmp_path):
    monkeypatch.setattr(orientation, "scores_for", lambda paths: [0.9] * len(paths))
    wear = [rec(tmp_path, "w1", section="wear")]
    wear[0].placement.label = "rust"
    board = {"wear": wear, "side": []}
    assert pipeline_end.orient_board(board, ("rust",), False) == 0 and wear[0].placement.label == "rust" and wear[0].scores.orient == ""
    assert pipeline_end.orient_board({"wear": [rec(tmp_path, "w2", section="wear")]}, (), False) == 1  # without a condition search the Wear section gets side rows too


def test_close_ups_may_need_a_stricter_score_than_whole_guns(monkeypatch):
    monkeypatch.setattr(orientation, "section_minimums", lambda: {"closeups": 0.55})
    monkeypatch.setattr(orientation, "model", lambda: (None, 0.25))
    assert orientation.result_for(0.52, "side").label == "left" and orientation.result_for(0.52, "closeups").label == "other"  # the same score: a side for a whole gun, unclear for a close-up
    assert orientation.result_for(0.6, "closeups").label == "left" and orientation.result_for(-0.6).label == "right"


def test_below_half_confidence_no_direction_is_stated_in_any_section(monkeypatch):
    monkeypatch.setattr(orientation, "section_minimums", lambda: {"closeups": 0.55})
    monkeypatch.setattr(orientation, "model", lambda: (None, 0.25))
    for section in ("side", "angles", "closeups", "wear", "disassembled", None):
        assert orientation.result_for(0.49, section).label == "other" and orientation.result_for(-0.49, section).label == "other"
    assert orientation.result_for(0.5, "side").label == "left" and orientation.result_for(-0.5, "side").label == "right"
