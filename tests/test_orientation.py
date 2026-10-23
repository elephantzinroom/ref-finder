"""C2: the Side section is ordered left side (muzzle right), right side (muzzle left), other; pictures are never mirrored or rotated."""

import numpy as np
from PIL import Image, ImageDraw

from wrf import export, orientation, pur, sorter
from wrf.config import Site, SiteList
from wrf.models import Candidate, ImageRecord, Scores

SITES = SiteList(sites=[Site("a.example", "high")])


def rifle(path, mirror=False, vertical=False, noisy=False, bullpup=False):
    """White background, a dark rifle silhouette: thin barrel at the left, receiver, tall stock at the right, magazine and grip below the rear half."""
    im = Image.new("RGB", (640, 320), "white")
    if noisy:  # a busy background: random colour blocks everywhere
        rng = np.random.default_rng(1)
        im = Image.fromarray(rng.integers(0, 255, (16, 32, 3), dtype=np.uint8)).resize((640, 320), Image.NEAREST)
    d = ImageDraw.Draw(im)
    d.rectangle((20, 150, 270, 165), fill=(30, 30, 30))  # barrel
    d.rectangle((270, 120, 400, 180), fill=(40, 40, 40))  # receiver
    d.polygon([(400, 130), (610, 110), (610, 210), (400, 185)], fill=(35, 35, 35))  # stock
    d.polygon([(310, 180), (340, 180), (352, 262), (322, 262)], fill=(30, 30, 30))  # magazine
    d.polygon([(372, 180), (396, 180), (405, 240), (381, 240)], fill=(30, 30, 30))  # pistol grip
    if bullpup:  # the magazine behind the grip, the stock short: both cues point to the same end only weakly
        d.polygon([(480, 180), (520, 180), (525, 270), (485, 270)], fill=(30, 30, 30))
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if vertical:
        im = im.transpose(Image.ROTATE_90)
    im.save(path)
    return path


def pistol(path, mirror=False):
    im = Image.new("RGB", (500, 330), "#eeeeee")
    d = ImageDraw.Draw(im)
    d.rectangle((40, 80, 400, 140), fill=(25, 25, 25))  # slide and barrel
    d.polygon([(300, 140), (400, 140), (400, 310), (330, 310)], fill=(30, 30, 30))  # grip and magazine
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    im.save(path)
    return path


def test_muzzle_left_is_the_right_side_and_muzzle_right_is_the_left_side(tmp_path):
    right = orientation.analyse(rifle(tmp_path / "r.png"))
    left = orientation.analyse(rifle(tmp_path / "l.png", mirror=True))
    assert right.label == "right" and "muzzle left" in right.why and right.confidence > 0.5
    assert left.label == "left" and "muzzle right" in left.why
    assert orientation.analyse(pistol(tmp_path / "p.png")).label == "right"
    assert orientation.analyse(pistol(tmp_path / "p2.png", mirror=True)).label == "left"


def test_unclear_pictures_stay_other_with_the_reason(tmp_path):
    vertical = orientation.analyse(rifle(tmp_path / "v.png", vertical=True))
    assert vertical.label == "other" and "horizontal" in vertical.why or "tilted" in vertical.why
    busy = orientation.analyse(rifle(tmp_path / "n.png", noisy=True))
    assert busy.label == "other" and "busy" in busy.why
    blank = Image.new("RGB", (300, 200), "white")
    blank.save(tmp_path / "b.png")
    assert orientation.analyse(tmp_path / "b.png").label == "other"
    assert orientation.analyse(tmp_path / "missing.png").label == "other"


def test_left_hand_models_are_recognised_in_many_languages_and_kept_out_unless_asked():
    for text in ["AR-15 left hand model", "Remington 700 left-handed", "LH version of the rifle", "Linkshänder Repetierbüchse", "винтовка для левшей", "Lefty bolt action",
                 "kulovnice pro leváky", "carabine pour gaucher", "Savage 110 LH model"]:
        assert orientation.is_left_hand_model(text), text
    for text in ["Left side view of an AK-74", "AK-74 right hand side", "Lehigh Valley", "Glock 17"]:
        assert not orientation.is_left_hand_model(text), text
    assert orientation.asked_left_hand("Remington 700 left handed") and not orientation.asked_left_hand("AK-74")


def rec(path, title="x", n=1):
    c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 640, 320, "t", title=title)
    r = ImageRecord(c, path=path, width=640, height=320, scores=Scores(right_gun=0.9, angle={"side": 0.9 - n * 0.01}))
    return r


def test_the_side_section_is_ordered_left_then_right_then_other_and_labelled(tmp_path):
    items = [rec(rifle(tmp_path / "1.png", vertical=True), n=1), rec(rifle(tmp_path / "2.png"), n=2), rec(rifle(tmp_path / "3.png", mirror=True), n=3),
             rec(rifle(tmp_path / "4.png", mirror=True), "Left hand model rifle", n=4), rec(rifle(tmp_path / "5.png"), n=5)]
    board = sorter.sort_records(items, SITES)
    side = board["side"]
    assert [r.placement.label for r in side] == ["left", "right", "right", "other", "left_hand"]
    assert [r.placement.rank for r in side] == [1, 2, 3, 4, 5]
    assert side[0].scores.orient_why.startswith("muzzle right") and side[3].scores.orient_why
    asked = sorter.sort_records([rec(rifle(tmp_path / "6.png", mirror=True), "Left hand model rifle", n=6)], SITES, left_hand=True)["side"]
    assert asked[0].placement.label == "left"  # the search itself asked for a left-hand model: it is judged like any other
    # file names carry the group, the board gets headings
    assert export.file_name(1, "a.example", tmp_path / "x.png", "left") == "01_left_a.example.png"
    images, labels, size = pur.layout(board)
    heads = [lb.text for lb in labels]
    assert "Left side (1)" in heads and "Right side (2)" in heads and "Other (1)" in heads and "Other: left-hand models (1)" in heads


def test_a_side_section_without_any_decided_picture_stays_as_it_was(tmp_path):
    items = [rec(rifle(tmp_path / "1.png", vertical=True), n=1), rec(tmp_path / "gone.png", n=2)]
    board = sorter.sort_records(items, SITES)
    assert [r.placement.label for r in board["side"]] == ["", ""] and all(r.scores.orient == "" for r in board["side"])
    assert [r.candidate.image_url[-5:] for r in board["side"]] == ["1.jpg", "2.jpg"]
