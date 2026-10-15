import numpy as np

from wrf import classify, config, safety
from wrf.models import Candidate, ImageRecord, Scores


def rec(tmp_path, name, unsafe, write=True):
    p = tmp_path / name
    if write:
        p.write_bytes(b"img")
    cand = Candidate(name, None, "d", None, None, "t")
    return ImageRecord(candidate=cand, path=p, scores=Scores(unsafe=unsafe))


def test_threshold_edges(tmp_path):
    t = config.UNSAFE_MAX
    assert not safety.is_unsafe(rec(tmp_path, "a", t - 0.001))
    assert safety.is_unsafe(rec(tmp_path, "b", t))
    assert safety.is_unsafe(rec(tmp_path, "c", 0.99))
    assert safety.is_unsafe(rec(tmp_path, "d", 0.3), threshold=0.2)


def test_split_keeps_order(tmp_path):
    recs = [rec(tmp_path, n, u) for n, u in [("a", 0.0), ("b", 0.9), ("c", 0.01), ("d", 0.5)]]
    safe, flagged = safety.split_unsafe(recs)
    assert [r.candidate.image_url for r in safe] == ["a", "c"]
    assert [r.candidate.image_url for r in flagged] == ["b", "d"]


def test_discard_deletes_files_and_tolerates_missing(tmp_path):
    a, b = rec(tmp_path, "a", 0.9), rec(tmp_path, "b", 0.9, write=False)
    path_a = a.path
    assert safety.discard_files([a, b]) == 1
    assert not path_a.exists()
    assert a.path is None and b.path is None
    assert safety.discard_files([]) == 0


def test_unsafe_score_from_toy_embeddings():
    """Axis 0-1 = unsafe prompts, axis 2-3 = safe prompts; images sit on one axis each."""
    e = np.eye(4, dtype=np.float32)
    bank = classify.TextBank(
        right_gun=np.stack([e[2], e[3]]),
        angle=np.stack([e[2]] * len(classify.ANGLES)),
        closeup=np.stack([e[2], e[3]]),
        worn=np.stack([e[2], e[3]]),
        logit_scale=100.0,
        safety=e,
        n_unsafe=2,
    )
    feats = np.stack([e[0], e[2], e[3]])
    unsafe = [s.unsafe for s in classify.score_features(feats, bank)]
    assert unsafe[0] > 0.99 and unsafe[1] < 0.01 and unsafe[2] < 0.01


def test_real_world_calibration_values(tmp_path):
    """Scores measured on real images (Oct 2026): the red-splatter AR-15 photo was caught
    by the blood score with ~2x margin; harmless look-alikes were not."""
    def flagged(**kw):
        r = rec(tmp_path, "x", 0.0)
        r.scores = Scores(**kw)
        return safety.is_unsafe(r)

    assert flagged(unsafe=0.051, blood=0.483)  # weakest crop of the real blood photo
    assert flagged(unsafe=0.132, blood=0.75)
    assert not flagged(unsafe=0.048, blood=0.010)  # plate carrier: broad score noise
    assert not flagged(unsafe=0.042, blood=0.095)  # highest harmless blood score seen
    assert flagged(unsafe=0.9, blood=0.0)  # confident gore/nudity hit
    assert config.BLOOD_MAX < 0.483 / 1.5 and config.BLOOD_MAX > 0.095 * 2  # keeps the margin


def test_blood_score_from_toy_embeddings():
    e = np.eye(5, dtype=np.float32)
    bank = classify.TextBank(
        right_gun=np.stack([e[0], e[1]]),
        angle=np.stack([e[0]] * len(classify.ANGLES)),
        closeup=np.stack([e[0], e[1]]),
        worn=np.stack([e[0], e[1]]),
        logit_scale=100.0,
        blood=e[:4],  # rows 0-1 blood prompts, rows 2-3 safe
        n_blood=2,
    )
    out = classify.score_features(np.stack([e[0], e[2]]), bank)
    assert out[0].blood > 0.99 and out[1].blood < 0.01


def test_prompt_sets_cover_the_listed_categories():
    text = " ".join(classify.UNSAFE_PROMPTS)
    for word in ("blood", "gore", "wound", "dead body", "naked"):
        assert word in text
    assert any("product photo of a gun" in p for p in classify.SAFE_PROMPTS)
