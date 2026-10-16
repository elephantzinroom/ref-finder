import pytest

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


# ---- the mainstream group (cap, duplicate preference) ------------------------------------


def real_sites():
    from wrf import config

    return config.load_sites()


@pytest.mark.parametrize("domain", [
    "pinterest.com", "www.pinterest.de", "pinterest.co.uk", "i.pinimg.com", "upload.wikimedia.org",
    "en.wikipedia.org", "i.redd.it", "preview.redd.it", "old.reddit.com", "i.imgur.com", "imgur.com",
    "wallpapercave.com", "wall.alphacoders.com", "ar.inspiredpencil.com", "suwalls.com",
])
def test_group_members(domain):
    from wrf.sites import is_mainstream

    assert is_mainstream(domain, real_sites()), domain


@pytest.mark.parametrize("domain", [
    "notpinterest.com", "pinterestcom.example", "smugmug.com", "rockislandauction.com",
    "osob.store", "forum.guns.ru", "imgur.example.org", "myredd.it.example",
])
def test_not_group_members(domain):
    from wrf.sites import is_mainstream

    assert not is_mainstream(domain, real_sites()), domain


def test_listed_site_is_never_mainstream_even_if_it_matches():
    from wrf.config import Site, SiteList
    from wrf.sites import is_mainstream

    sites = SiteList(sites=[Site("imgur.com", "high")], mainstream=["imgur.com", "pinterest.*"])
    assert not is_mainstream("i.imgur.com", sites)  # the user listed it: their explicit choice
    assert is_mainstream("pinterest.fr", sites)


def test_candidate_counts_when_only_the_image_host_is_mainstream():
    from wrf.models import Candidate
    from wrf.sites import candidate_is_mainstream

    sites = real_sites()
    via_host = Candidate("https://i.pinimg.com/originals/a.jpg", "https://blog.example/post", "blog.example",
                         None, None, "t")
    plain = Candidate("https://cdn.shop.example/a.jpg", "https://shop.example/p", "shop.example", None, None, "t")
    assert candidate_is_mainstream(via_host, sites) and not candidate_is_mainstream(plain, sites)
