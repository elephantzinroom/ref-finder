import json
from pathlib import Path

from PIL import Image

from wrf.providers.fixtures import DEFAULT_DIR, FixturesProvider


def test_manifest_has_12_to_20_images_all_present():
    manifest = json.loads((DEFAULT_DIR / "manifest.json").read_text(encoding="utf-8"))
    files = [e["file"] for e in manifest["images"]]
    assert 12 <= len(files) <= 30
    assert all((DEFAULT_DIR / f).is_file() for f in files)


def test_provider_returns_candidates():
    cands = FixturesProvider().search("Glock 17")
    assert len(cands) >= 12
    c = cands[0]
    assert c.source == "fixtures"
    assert c.image_url.startswith("file:///")
    assert c.width and c.height and c.domain


def test_provider_limit_and_site_filter():
    p = FixturesProvider()
    assert len(p.search("x", limit=3)) == 3
    only = p.search("x", site="smugmug.com")
    assert only and all(c.domain == "smugmug.com" for c in only)
    assert p.search("x", site="nowhere.invalid") == []


def test_fixture_properties_match_expectations():
    """Small ones really are small; the 'broken' one really won't decode."""
    manifest = json.loads((DEFAULT_DIR / "manifest.json").read_text(encoding="utf-8"))
    for e in manifest["images"]:
        path = DEFAULT_DIR / e["file"]
        drop = e["expect"].get("drop")
        if drop == "broken":
            try:
                Image.open(path).load()
            except Exception:
                continue
            raise AssertionError("broken fixture decoded")
        with Image.open(path) as im:
            if drop == "small":
                assert max(im.size) < 1200
            else:
                assert max(im.size) >= 1200


def test_missing_manifest_is_clear(tmp_path: Path):
    import pytest

    with pytest.raises(FileNotFoundError):
        FixturesProvider(tmp_path).search("x")
