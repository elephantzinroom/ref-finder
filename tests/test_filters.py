import pytest

from wrf import checks, filters
from wrf.models import Candidate, ImageRecord, Scores


def test_parse_accepts_known_names_and_none():
    assert filters.parse("graphic, Blurry") == {"graphic", "blurry"}
    assert filters.parse("none") == filters.parse("") == frozenset()
    with pytest.raises(ValueError, match="unknown filter airsoft"):
        filters.parse("graphic,airsoft")  # the always-on filters cannot be switched off


def test_off_line_lists_only_what_is_off():
    assert filters.off_line([]) == ""
    assert filters.off_line(["blurry", "stock"]) == "Filters switched off: stock photo filter, blurry image filter (blurry ones ranked last)."


def test_blurry_images_are_kept_and_marked_when_allowed(tmp_path):
    from PIL import Image

    path = tmp_path / "flat.png"
    Image.new("RGB", (1500, 1000), (120, 120, 120)).save(path)  # no detail at all: blurry
    rec = ImageRecord(candidate=Candidate("u", None, "d", None, None, "t"), path=path)
    kept, dropped = checks.basic([rec])
    assert kept == [] and [d.reason for d in dropped] == ["blurry"]
    rec2 = ImageRecord(candidate=Candidate("u", None, "d", None, None, "t"), path=path)
    kept, dropped = checks.basic([rec2], keep_blurry=True)
    assert kept == [rec2] and dropped == [] and rec2.scores.blurry
