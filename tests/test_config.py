import pytest

from wrf import config
from wrf.models import Candidate, ImageRecord


def test_real_sites_file_loads():
    sites = config.load_sites()
    domains = {s.domain for s in sites.sites}
    assert "smugmug.com" in domains
    assert all(s.priority in config.PRIORITIES for s in sites.sites)
    assert "pinterest.com" in sites.mainstream


def test_sites_custom_file(tmp_path):
    f = tmp_path / "sites.toml"
    f.write_text(
        '[[site]]\ndomain = "Forum.Example"\npriority = "high"\n'
        '[mainstream]\ndomains = ["Stock.Example"]\n',
        encoding="utf-8",
    )
    sites = config.load_sites(f)
    assert sites.sites[0].domain == "forum.example"
    assert sites.sites[0].priority == "high"
    assert sites.mainstream == ["stock.example"]


def test_sites_bad_priority(tmp_path):
    f = tmp_path / "sites.toml"
    f.write_text('[[site]]\ndomain = "x.example"\npriority = "urgent"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        config.load_sites(f)


def test_env_loads_fake_file(tmp_path):
    f = tmp_path / ".env"
    f.write_text("SEARXNG_URL=http://localhost:9999\nSOMETHING_ELSE=\n", encoding="utf-8")
    env = config.load_env(f)
    assert env == {"SEARXNG_URL": "http://localhost:9999"}


def test_env_missing_file(tmp_path):
    assert config.load_env(tmp_path / "nope.env") == {}


def test_image_record_defaults():
    c = Candidate("http://a/b.jpg", None, "a", None, None, "fixtures")
    rec = ImageRecord(candidate=c)
    assert rec.placement is None
    assert rec.scores.right_gun == 0.0
