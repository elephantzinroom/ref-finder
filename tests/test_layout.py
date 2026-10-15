import numpy as np

from wrf import classify, config, layout
from wrf.models import Candidate, ImageRecord, Scores


def rec(name, collage):
    return ImageRecord(candidate=Candidate(name, None, "d", None, None, "t"), scores=Scores(collage=collage))


def test_threshold_edges():
    t = config.COLLAGE_MAX
    assert not layout.is_collage(rec("a", t - 0.001))
    assert layout.is_collage(rec("b", t))
    assert layout.is_collage(rec("c", 0.3), threshold=0.2)


def test_split_keeps_order():
    recs = [rec("a", 0.1), rec("b", 0.95), rec("c", 0.69), rec("d", 0.7)]
    keep, drop = layout.split_collages(recs)
    assert [r.candidate.image_url for r in keep] == ["a", "c"]
    assert [r.candidate.image_url for r in drop] == ["b", "d"]
    assert layout.split_collages([]) == ([], [])


def test_collage_and_clutter_scores_from_toy_embeddings():
    e = np.eye(6, dtype=np.float32)
    bank = classify.TextBank(
        right_gun=np.stack([e[0], e[1]]),
        angle=np.stack([e[0]] * len(classify.ANGLES)),
        closeup=np.stack([e[0], e[1]]),
        worn=np.stack([e[0], e[1]]),
        logit_scale=100.0,
        layout=e[:4],  # rows 0-1 bad (collage), rows 2-3 good (single)
        n_collage=2,
        clutter=e[:3],  # row 0 clean, rows 1-2 cluttered
    )
    feats = np.stack([e[0], e[2], e[1]])
    out = classify.score_features(feats, bank)
    assert out[0].collage > 0.99 and out[1].collage < 0.01  # image 0 matches a bad prompt
    assert out[0].clutter < 0.01  # image 0 matches the clean prompt
    assert out[2].clutter > 0.99  # image 2 matches a cluttered prompt


def test_oblique_score_from_toy_embeddings():
    e = np.eye(4, dtype=np.float32)
    bank = classify.TextBank(
        right_gun=e[:2], angle=np.stack([e[0]] * len(classify.ANGLES)), closeup=e[:2], worn=e[:2],
        oblique=e[:2],  # row 0 = flat, row 1 = oblique
    )
    out = classify.score_features(np.stack([e[0], e[1]]), bank)
    assert out[0].oblique < 0.01 and out[1].oblique > 0.99


def test_missing_banks_score_zero():
    e = np.eye(2, dtype=np.float32)
    angle = np.stack([e[0]] * len(classify.ANGLES))
    bank = classify.TextBank(right_gun=e, angle=angle, closeup=e, worn=e)
    s = classify.score_features(e, bank)[0]
    assert s.unsafe == 0.0 and s.collage == 0.0 and s.clutter == 0.0


def test_prompt_wording_rules():
    """Guns are described generically (rifles too); flat-lying-from-above is a side view;
    top view means looking down onto the slide/receiver."""
    everything = " ".join(
        list(classify.ANGLES.values()) + list(classify.gun_prompts("AR-15")) + list(classify.CLUTTER_PROMPTS)
    )
    assert "pistol" not in everything
    assert "AR-15" in classify.gun_prompts("AR-15")[0]
    side = classify.ANGLES["side"]
    assert "lying flat" in side and "from directly above" in side
    top = classify.ANGLES["top"]
    assert "looking straight down" in top and ("slide" in top or "receiver" in top)
    assert "lying" not in top  # a gun lying flat is never a "top" view
    bad = " ".join(classify.COLLAGE_PROMPTS)
    for word in ("collage", "infographic", "comparison", "text"):
        assert word in bad
