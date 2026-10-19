import numpy as np
import pytest

from wrf import classify, config, disassembled, sorter
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord, Scores
from wrf.origin import load_regions


def cand(title="", image="https://x.example/a.jpg", page="https://x.example/p"):
    return Candidate(image, page, "x.example", None, None, "t", title=title)


@pytest.mark.parametrize("text", [
    "AK-74 field strip", "Glock 17 disassembled", "Mosin takedown guide", "Colt exploded view",
    "АК-74 неполная разборка", "разобранный ПМ", "Zerlegung des G3", "Zerlegt: Sturmgewehr 57", "vz. 58 rozebraná",
    "karabin rozłożona", "démontage du MAS 36", "AK-47 分解", "AK 拆解图", "M1 Garand 分解図", "AK 분해",
])
def test_taken_apart_words_in_every_region_language(text):
    assert disassembled.text_hit(cand(title=text)), text


@pytest.mark.parametrize("text", ["AK-74 side view", "Glock 17 Gen 4", "Beretta 92 cleaning kit", "assembled rifle", ""])
def test_ordinary_titles_do_not_hit(text):
    assert not disassembled.text_hit(cand(title=text))


def test_words_also_work_in_urls_and_every_language_has_terms():
    assert disassembled.text_hit(cand(image="https://x.example/ak-74-field-strip-01.jpg"))
    assert disassembled.text_hit(cand(page="https://forum.example/%D0%BD%D0%B5%D0%BF%D0%BE%D0%BB%D0%BD%D0%B0%D1%8F-%D1%80%D0%B0%D0%B7%D0%B1%D0%BE%D1%80%D0%BA%D0%B0"))
    assert {"en", "ru", "cs", "de", "pl", "zh"} <= set(load_regions()["disassembly_terms"])


def test_text_raises_the_score_and_the_section_comes_before_closeups():
    r = ImageRecord(candidate=cand(title="AK-74 field strip"), scores=Scores(right_gun=0.9, closeup=0.9, disassembled=0.6, angle={"side": 0.9}))
    other = ImageRecord(candidate=cand(title="AK-74"), scores=Scores(right_gun=0.9, closeup=0.9))
    assert disassembled.apply_text([r, other]) == 1
    assert r.scores.disassembled == config.DISASSEMBLED_MIN
    board = sorter.sort_records([r, other], SiteList())
    assert board["disassembled"] == [r] and board["closeups"] == [other]  # a field strip is not a close-up
    assert list(board).index("disassembled") < list(board).index("closeups")


def test_text_never_saves_a_wrong_gun():
    r = ImageRecord(candidate=cand(title="field strip"), scores=Scores(right_gun=0.05))
    disassembled.apply_text([r])
    assert sorter.sort_records([r], SiteList())["disassembled"] == []


def test_score_features_reads_the_taken_apart_direction():
    e = np.eye(4, dtype=np.float32)
    bank = classify.TextBank(
        right_gun=np.stack([e[0], e[3]]), angle=np.stack([e[0]] * len(classify.ANGLES)), closeup=np.stack([e[1], e[3]]),
        worn=np.stack([e[2], e[3]]), disassembled=np.stack([e[1], e[0]]),
    )
    feats = np.stack([e[1], e[0]])
    s = classify.score_features(feats, bank)
    assert s[0].disassembled > 0.99 and s[1].disassembled < 0.01


def test_prompts_and_threshold_are_the_calibrated_ones():
    assert classify.DISASSEMBLED_PROMPTS[0] == "a disassembled gun with its parts laid out"
    assert "a field stripped rifle" in classify.DISASSEMBLED_PROMPTS and "gun parts on a table" in classify.DISASSEMBLED_PROMPTS
    assert config.DISASSEMBLED_MIN == 0.9
