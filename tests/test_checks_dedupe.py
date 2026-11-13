import json

import numpy as np
from PIL import Image

from wrf import checks, dedupe
from wrf.models import Candidate, ImageRecord
from wrf.providers.fixtures import DEFAULT_DIR

MANIFEST = json.loads((DEFAULT_DIR / "manifest.json").read_text(encoding="utf-8"))["images"]


def fixture_records() -> list[ImageRecord]:
    recs = []
    for e in MANIFEST:
        cand = Candidate(e["file"], e["page_url"], e["domain"], e["width"], e["height"], "fixtures")
        recs.append(ImageRecord(candidate=cand, path=DEFAULT_DIR / e["file"]))
    return recs


def names(recs) -> set[str]:
    return {r.candidate.image_url for r in recs}


# ---- pure helpers -----------------------------------------------------------------

def test_size_and_sharpness_boundaries():
    assert checks.is_big_enough(1200, 100, 1200)
    assert checks.is_big_enough(100, 1200, 1200)
    assert not checks.is_big_enough(1199, 1199, 1200)
    assert checks.is_sharp(100.0, 100.0)
    assert not checks.is_sharp(99.9, 100.0)


def test_split_reported_size():
    def c(name, w, h):
        return Candidate(name, None, "d", w, h, "t")

    cands = [
        c("big", 2000, 1000),
        c("small", 640, 400),
        c("tall_ok", 800, 1200),  # long side exactly at the limit
        c("unknown", None, None),  # never skipped: checked after download
        c("half_known", 640, None),
        c("zero", 0, 0),
    ]
    kept, small = checks.split_reported_size(cands, 1200)
    assert [x.image_url for x in kept] == ["big", "tall_ok", "unknown", "half_known", "zero"]
    assert [x.image_url for x in small] == ["small"]
    assert checks.split_reported_size([], 1200) == ([], [])


def test_laplacian_variance_sharp_vs_flat():
    rng = np.random.default_rng(0)
    noisy = rng.integers(0, 255, (400, 600), dtype=np.uint8)
    flat = np.full((400, 600), 128, dtype=np.uint8)
    assert checks.laplacian_variance(noisy) > 1000
    assert checks.laplacian_variance(flat) == 0


def test_laplacian_variance_is_size_independent():
    """The same picture at 2x size should score about the same (measured at 800 px)."""
    rng = np.random.default_rng(1)
    small = np.kron(rng.integers(0, 255, (600, 800), dtype=np.uint8), np.ones((1, 1), dtype=np.uint8))
    big = np.kron(small, np.ones((2, 2), dtype=np.uint8))
    a, b = checks.laplacian_variance(small), checks.laplacian_variance(big)
    assert abs(a - b) / a < 0.35


# ---- checks.basic on fixtures -----------------------------------------------------

def test_basic_drops_exactly_what_the_manifest_expects():
    kept, dropped = checks.basic(fixture_records())
    expected = {e["file"]: e["expect"].get("drop") for e in MANIFEST}
    got = {d.record.candidate.image_url: d.reason for d in dropped}
    assert got == {f: why for f, why in expected.items() if why}
    assert names(kept) == {f for f, why in expected.items() if not why}


def test_basic_fills_size_and_blur_and_keeps_order():
    kept, _ = checks.basic(fixture_records())
    assert all(r.width and r.height and r.scores.blur > 0 for r in kept)
    order = [e["file"] for e in MANIFEST]
    assert [r.candidate.image_url for r in kept] == [f for f in order if f in names(kept)]


def test_basic_missing_file():
    cand = Candidate("x", None, "x", None, None, "t")
    kept, dropped = checks.basic([ImageRecord(candidate=cand, path=None)])
    assert kept == [] and dropped[0].reason == "missing"


# ---- dedupe -----------------------------------------------------------------------

def test_collapse_fixtures_keeps_originals_only():
    kept, _ = checks.basic(fixture_records())
    unique, report = dedupe.collapse(kept)
    assert report == {
        "dup_exact.jpg": "side_a.jpg",
        "dup_resized.jpg": "side_b.jpg",
        "dup_lowq.jpg": "angle.jpg",
    }
    assert names(unique) == names(kept) - set(report)
    # distinct pictures are never merged
    assert len(unique) == len({e["file"] for e in MANIFEST if e["expect"].get("keep") is True})


def _rec(tmp_path, name, size, seed=0):
    """Same noise picture at any 3:2 size, so different sizes are true duplicates."""
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)
    img = Image.fromarray(arr).resize(size, Image.NEAREST)
    p = tmp_path / name
    img.save(p, "PNG")
    cand = Candidate(name, None, "d", None, None, "t")
    return ImageRecord(candidate=cand, path=p, width=size[0], height=size[1])


def test_collapse_prefers_larger_even_if_later(tmp_path):
    small = _rec(tmp_path, "small.png", (900, 600))
    big = _rec(tmp_path, "big.png", (1500, 1000))
    kept, report = dedupe.collapse([small, big])
    assert [r.candidate.image_url for r in kept] == ["big.png"]
    assert report == {"small.png": "big.png"}


def test_collapse_ties_go_to_earliest(tmp_path):
    a = _rec(tmp_path, "a.png", (1200, 800))
    b = _rec(tmp_path, "b.png", (1200, 800))
    kept, report = dedupe.collapse([a, b])
    assert [r.candidate.image_url for r in kept] == ["a.png"]
    assert report == {"b.png": "a.png"}


def test_collapse_chain_repoints_to_final_winner(tmp_path):
    s = _rec(tmp_path, "s.png", (600, 400))
    m = _rec(tmp_path, "m.png", (900, 600))
    l = _rec(tmp_path, "l.png", (1500, 1000))
    kept, report = dedupe.collapse([s, m, l])
    assert [r.candidate.image_url for r in kept] == ["l.png"]
    assert report == {"s.png": "l.png", "m.png": "l.png"}


def test_collapse_keeps_unhashable_and_empty(tmp_path):
    good = _rec(tmp_path, "g.png", (1200, 800))
    bad = ImageRecord(candidate=Candidate("bad", None, "d", None, None, "t"), path=tmp_path / "nope.png")
    kept, report = dedupe.collapse([bad, good])
    assert names(kept) == {"bad", "g.png"} and report == {}
    assert dedupe.collapse([]) == ([], {})


# ---- mainstream copies always lose a duplicate group ------------------------------------

def test_non_mainstream_copy_wins_even_if_smaller_and_later(tmp_path):
    big_pin = _rec(tmp_path, "pin.png", (1500, 1000))
    small_shop = _rec(tmp_path, "shop.png", (900, 600))
    is_main = lambda r: r.candidate.image_url.startswith("pin")  # noqa: E731
    kept, report = dedupe.collapse([big_pin, small_shop], is_mainstream=is_main)
    assert [r.candidate.image_url for r in kept] == ["shop.png"]
    assert report == {"pin.png": "shop.png"}
    # without the preference the larger one would win (unchanged default behaviour)
    kept, _ = dedupe.collapse([big_pin, small_shop])
    assert [r.candidate.image_url for r in kept] == ["pin.png"]


def test_two_mainstream_copies_fall_back_to_size_then_order(tmp_path):
    a = _rec(tmp_path, "pin_a.png", (900, 600))
    b = _rec(tmp_path, "pin_b.png", (1500, 1000))
    kept, _ = dedupe.collapse([a, b], is_mainstream=lambda r: True)
    assert [r.candidate.image_url for r in kept] == ["pin_b.png"]


def test_mainstream_preference_only_applies_inside_a_duplicate_group(tmp_path):
    pin_only = _rec(tmp_path, "pin_unique.png", (1500, 1000), seed=5)
    shop = _rec(tmp_path, "shop.png", (900, 600), seed=9)
    kept, report = dedupe.collapse([pin_only, shop], is_mainstream=lambda r: r.candidate.image_url.startswith("pin"))
    assert {r.candidate.image_url for r in kept} == {"pin_unique.png", "shop.png"} and report == {}


def test_chain_prefers_the_non_mainstream_copy_across_three(tmp_path):
    pin = _rec(tmp_path, "pin.png", (1500, 1000))
    shop_small = _rec(tmp_path, "shop_small.png", (600, 400))
    shop_mid = _rec(tmp_path, "shop_mid.png", (900, 600))
    kept, report = dedupe.collapse([pin, shop_small, shop_mid], is_mainstream=lambda r: r.candidate.image_url.startswith("pin"))
    assert [r.candidate.image_url for r in kept] == ["shop_mid.png"]
    assert set(report) == {"pin.png", "shop_small.png"} and set(report.values()) == {"shop_mid.png"}


def test_open_licence_copy_beats_a_bigger_closed_copy(tmp_path):
    big_closed = _rec(tmp_path, "closed.png", (1800, 1200))
    small_open = _rec(tmp_path, "open.png", (1300, 867))
    is_open = lambda r: r.candidate.image_url.startswith("open")  # noqa: E731
    kept, report = dedupe.collapse([big_closed, small_open], is_open=is_open)
    assert [r.candidate.image_url for r in kept] == ["open.png"]
    assert report == {"closed.png": "open.png"}
    # a mainstream copy still loses first; open licence only decides between the others
    kept, _ = dedupe.collapse([big_closed, small_open], is_mainstream=lambda r: r is small_open, is_open=is_open)
    assert [r.candidate.image_url for r in kept] == ["closed.png"]
