"""A2: game / 3D-render domains never stay in the learned store."""

import json
import tomllib

from wrf import blocklist, config, learned


def test_every_game_domain_is_refused_for_learning():
    games = blocklist.merge_banned_sections(tomllib.load(open(blocklist.DATA_FILE, "rb")))["blocked"]["games"]["domains"]
    sites = config.load_sites()
    for d in games:
        assert not learned.eligible(d, sites, set()), d
        assert not learned.eligible("www." + d, sites, set()), d


def test_loading_an_old_file_drops_game_domains_and_keeps_the_others(tmp_path):
    path = tmp_path / "learned_sites.json"
    path.write_text(json.dumps({"version": 1, "blocked": {}, "regions": {"us": {
        "artstation.com": {"score": 0.4, "runs": 2}, "www.artstation.com": {"score": 0.3, "runs": 1}, "forum.example": {"score": 0.5, "runs": 3}}}}),
        encoding="utf-8")
    store = learned.load(path)
    assert set(store["us"]) == {"forum.example"}
