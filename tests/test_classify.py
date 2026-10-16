import time

import numpy as np
import pytest

from wrf import checks, classify
from wrf.models import Candidate, ImageRecord
from wrf.providers.fixtures import DEFAULT_DIR, FixturesProvider


def unit(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def fake_bank():
    """4-dim toy embedding space: axis 0 = gun, 1 = closeup, 2 = worn, 3 = other."""
    e = np.eye(4, dtype=np.float32)
    return classify.TextBank(
        right_gun=np.stack([e[0]] + [e[3]] * len(classify.NEGATIVE_GUN_PROMPTS)),
        angle=np.stack([e[i % 4] for i in range(len(classify.ANGLES))]),
        closeup=np.stack([e[1], e[3]]),
        worn=np.stack([e[2], e[3]]),
        logit_scale=100.0,
    )


def test_softmax_sums_to_one_and_is_stable():
    p = classify.softmax(np.array([[1000.0, 1001.0, 999.0]]))
    assert np.isclose(p.sum(), 1.0) and np.all((p >= 0) & (p <= 1))


def test_gun_prompts_use_name_and_negatives():
    prompts = classify.gun_prompts("CZ 75")
    assert prompts[0] == "a photo of a real CZ 75 firearm"  # generic: rifles are not pistols
    assert len(prompts) == 1 + len(classify.NEGATIVE_GUN_PROMPTS)


def test_score_features_picks_the_right_axis():
    feats = unit([[1, 0, 0, 0], [0, 0, 0, 1], [0, 1, 1, 0]])
    scores = classify.score_features(feats, fake_bank())
    assert scores[0].right_gun > 0.9 and scores[1].right_gun < 0.1
    # image 2 matches neither the gun nor the negatives: right_gun falls to uniform 1/6
    assert scores[2].closeup > 0.9 and scores[2].worn > 0.9
    assert np.isclose(scores[2].right_gun, 1 / 6, atol=0.01)
    for s in scores:
        assert 0 <= s.right_gun <= 1 and 0 <= s.closeup <= 1 and 0 <= s.worn <= 1
        assert set(s.angle) == set(classify.ANGLES)
        assert np.isclose(sum(s.angle.values()), 1.0)


def test_score_features_empty():
    assert classify.score_features(np.zeros((0, 4), dtype=np.float32), fake_bank()) == []


def test_score_empty_records_needs_no_model():
    assert classify.score([], "Glock 17") == []


# ---- integration: real CLIP on the synthetic fixtures (needs cached/downloadable weights)

@pytest.fixture(scope="module")
def clip_ready():
    try:
        classify._load_model()
    except Exception as exc:  # no weights and no network
        pytest.skip(f"CLIP weights unavailable: {exc}")


def test_scoring_works_on_a_fresh_thread(clip_ready):
    """Regression: the window runs each search on a new thread, where torch grad mode is
    back on. Scoring there used to fail with "Can't call numpy() on Tensor that requires grad"."""
    import threading

    cands = FixturesProvider().search("Glock 17")[:2]
    recs = [
        ImageRecord(candidate=c, path=DEFAULT_DIR / c.image_url.rsplit("/", 1)[-1]) for c in cands
    ]
    errors: list[BaseException] = []

    def work():
        try:
            classify.score(recs, "A Brand New Gun Name")  # new name: also needs fresh text embeddings
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t = threading.Thread(target=work)
    t.start()
    t.join()
    assert errors == []
    assert all(0 <= r.scores.right_gun <= 1 for r in recs)


def test_real_clip_on_fixtures_in_range_and_fast(clip_ready, tmp_path):
    cands = FixturesProvider().search("Glock 17")
    recs = [
        ImageRecord(candidate=c, path=DEFAULT_DIR / c.image_url.rsplit("/", 1)[-1]) for c in cands
    ]
    kept, _ = checks.basic(recs)
    assert len(kept) >= 8
    t0 = time.perf_counter()
    classify.score(kept, "Glock 17")
    elapsed = time.perf_counter() - t0
    assert elapsed < 120  # task limit: under 2 min on CPU
    for r in kept:
        s = r.scores
        assert 0 <= s.right_gun <= 1 and 0 <= s.closeup <= 1 and 0 <= s.worn <= 1
        assert all(0 <= v <= 1 for v in s.angle.values())
        assert 0 <= s.unsafe <= 1  # filled by the same embeddings, no second pass
        assert 0 <= s.collage <= 1 and 0 <= s.clutter <= 1
        assert s.blur > 0  # kept from checks.basic


def test_game_score_uses_the_game_direction():
    e = np.eye(4, dtype=np.float32)
    bank = fake_bank()
    bank.game = np.stack([e[2], e[0]])  # axis 2 = game look, axis 0 = real look
    scores = classify.score_features(unit([[0, 0, 1, 0], [1, 0, 0, 0]]), bank)
    assert scores[0].game > 0.99 and scores[1].game < 0.01
    assert classify.score_features(unit([[1, 0, 0, 0]]), fake_bank())[0].game == 0.0  # no bank: 0


def test_score_keeps_blur_and_the_blurry_mark(monkeypatch, tmp_path):
    from wrf.models import Candidate, ImageRecord, Scores

    monkeypatch.setattr(classify, "encode_images", lambda paths, batch_size=0: unit([[1, 0, 0, 0]]))
    monkeypatch.setattr(classify, "text_bank", lambda gun: fake_bank())
    rec = ImageRecord(candidate=Candidate("u", None, "d", None, None, "t"), path=tmp_path / "x.jpg",
                      scores=Scores(blur=12.5, blurry=True))
    classify.score([rec], "Glock 17")
    assert rec.scores.blur == 12.5 and rec.scores.blurry and rec.scores.right_gun > 0.5
