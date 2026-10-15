from wrf.config import Site, SiteList
from wrf.sites import MAINSTREAM, UNLISTED, domain_score

SITES = SiteList(
    sites=[
        Site("forum.example", "high"),
        Site("shop.example", "medium"),
        Site("meh.example", "low"),
    ],
    mainstream=["pinterest.com", "wikimedia.org"],
)


def test_listed_beats_unlisted_beats_mainstream():
    high = domain_score("forum.example", SITES)
    mid = domain_score("shop.example", SITES)
    low = domain_score("meh.example", SITES)
    other = domain_score("random.example", SITES)
    main = domain_score("pinterest.com", SITES)
    assert high > mid > low > other == UNLISTED > main == MAINSTREAM


def test_subdomains_www_and_case():
    assert domain_score("WWW.Forum.Example", SITES) == domain_score("forum.example", SITES)
    assert domain_score("cdn.forum.example", SITES) == domain_score("forum.example", SITES)
    assert domain_score("upload.wikimedia.org", SITES) == MAINSTREAM


def test_lookalike_domains_do_not_match():
    assert domain_score("notforum.example", SITES) == UNLISTED
    assert domain_score("forum.example.evil.test", SITES) == UNLISTED


def test_learned_scores_only_move_unlisted_domains():
    learned = {"found.example": 0.9, "pinterest.com": 0.9, "forum.example": 0.0, "bad.example": 7}
    assert domain_score("found.example", SITES, learned) == 0.9
    assert domain_score("pinterest.com", SITES, learned) == MAINSTREAM
    assert domain_score("forum.example", SITES, learned) == 1.0
    assert domain_score("bad.example", SITES, learned) == 1.0  # clamped


def test_empty_site_list():
    assert domain_score("anything.example", SiteList()) == UNLISTED
