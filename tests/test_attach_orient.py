"""W4: which way an attachment points on an attachment board (riflescope objective bell, weapon light head; everything else is Other)."""

import cv2
import numpy as np
import pytest

from wrf import attach_orient, config, sorter
from wrf.models import Candidate, ImageRecord, Scores


def _picture(tmp_path, name, wide_end="right", wide=34, narrow=20, tilt=False):
    """A dark tube on a plain white background, one end wider (a scope's objective bell)."""
    img = np.full((140, 400, 3), 245, np.uint8)
    for x in range(40, 360):
        t = (x - 40) / 320
        w = narrow + (wide - narrow) * (t ** 6 if wide_end == "right" else (1 - t) ** 6)
        cv2.line(img, (x, int(70 - w / 2)), (x, int(70 + w / 2)), (50, 50, 50), 1)
    if tilt:
        img = cv2.warpAffine(img, cv2.getRotationMatrix2D((200, 70), 40, 1.0), (400, 140), borderValue=(245, 245, 245))
    path = tmp_path / f"{name}.png"
    cv2.imwrite(str(path), img)
    return path


def _rec(path, kind, name, n=1):
    c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title=f"{name} side")
    return ImageRecord(c, width=900, height=600, path=path, scores=Scores(attach=kind, attach_name=name, angle={"side": 0.9}, attach_view={"side": 0.9, "angled": 0.05}))


def test_only_riflescopes_and_lights_have_a_front_that_can_be_told():
    assert attach_orient.cue(Scores(attach="optic", attach_name="Leupold Mark 4")) == "bell"
    assert attach_orient.cue(Scores(attach="light", attach_name="SureFire M600")) == "head"
    for kind, name in (("optic", "Aimpoint CompM4"), ("optic", "EOTech 552"), ("optic", "Trijicon ACOG"), ("optic", "PSO-1"), ("suppressor", "PBS-1"), ("laser", "PEQ-15"), ("grip", "Magpul AFG"), ("mount", "Picatinny")):
        assert attach_orient.cue(Scores(attach=kind, attach_name=name)) == "", name


def test_every_riflescope_name_is_a_real_table_entry():
    from wrf import attachments

    names = {e["n"][0] for e in attachments.table().entries if e["type"] == "optic"}
    assert attach_orient.BELL <= names, sorted(attach_orient.BELL - names)


@pytest.mark.parametrize("wide_end", ["left", "right"])
def test_the_wider_end_is_the_front(tmp_path, wide_end):
    res = attach_orient.analyse(_picture(tmp_path, "scope", wide_end), "objective bell")
    assert res.label == wide_end and res.confidence > 0.3 and "objective bell" in res.why


def test_equal_ends_a_tilted_or_busy_picture_stay_other(tmp_path):
    assert attach_orient.analyse(_picture(tmp_path, "tube", wide=20, narrow=20), "lamp head").label == "other"
    assert attach_orient.analyse(_picture(tmp_path, "tilted", tilt=True), "lamp head").label == "other"
    noise = tmp_path / "noise.png"
    cv2.imwrite(str(noise), np.random.default_rng(1).integers(0, 255, (140, 400, 3), dtype=np.uint8))
    assert attach_orient.analyse(noise, "objective bell").label == "other"
    assert attach_orient.analyse(tmp_path / "missing.png", "objective bell").label == "other"  # a missing file never stops a run


def test_the_side_section_of_an_attachment_board_is_ordered_left_right_other(tmp_path):
    sites = config.SiteList(sites=[])
    recs = [
        _rec(_picture(tmp_path, "a", "right"), "optic", "Leupold Mark 4", 1), _rec(_picture(tmp_path, "b", "left"), "optic", "Leupold Mark 4", 2),
        _rec(_picture(tmp_path, "c", wide=20, narrow=20), "optic", "Leupold Mark 4", 3), _rec(_picture(tmp_path, "d", "right"), "optic", "Aimpoint CompM4", 4),
    ]
    board = sorter.sort_records(recs, sites, attachments_board=True)
    labels = [(r.candidate.image_url[-6:], r.placement.label) for r in board["side"]]
    assert [lab for _, lab in labels] == ["side:left", "side:right", "side:other", "side:other"]  # (0.20.5: left first, then right) the Aimpoint (no bell) is never guessed
    assert recs[3].scores.orient == "other" and "no front end" in recs[3].scores.orient_why
    assert "wider end" in recs[0].scores.orient_why


def test_a_side_section_with_nothing_decided_stays_unlabelled(tmp_path):
    sites = config.SiteList(sites=[])
    recs = [_rec(_picture(tmp_path, "e", wide=20, narrow=20), "optic", "Leupold Mark 4", 1), _rec(_picture(tmp_path, "f", "right"), "suppressor", "PBS-1", 2)]
    board = sorter.sort_records(recs, sites, attachments_board=True)
    assert all(r.placement.label == "" for r in board["side"]) and all(r.scores.orient == "" for r in board["side"])
