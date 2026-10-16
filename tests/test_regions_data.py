"""Sanity checks on the bundled routing data (src/wrf/data/regions.toml)."""

import tomllib
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "src" / "wrf" / "data" / "regions.toml"
REGIONS = tomllib.loads(DATA.read_text(encoding="utf-8"))

CHOSEN = {
    "ru": {"osob.store", "mag-shp.ru", "artemida-hunter.ru", "rosalon.ru", "forum.guns.ru"},
    "dach": {"kotte-zeller.de", "waffen-niedermeier.de"},
    "cz": {"sberatelskezbrane.cz"},
    "pl": {"okop.com.pl"},
    "us": {"militariazone.com"},
}
NOT_RETRIED = {"dorotheum.com", "mjlmilitaria.com", "deactivated-guns.co.uk", "onebid.pl",
               "ohotaktiv.ru", "air-gun.ru", "sallyantiques.co.uk"}


def seeds(region):
    return {s["domain"]: s for s in REGIONS["regions"][region]["seeds"]}


@pytest.mark.parametrize("region", sorted(CHOSEN))
def test_chosen_seeds_are_present_and_verified(region):
    got = seeds(region)
    for domain in CHOSEN[region]:
        assert domain in got, domain
        assert got[domain]["verified"] is True
        assert got[domain]["note"]


def test_refused_and_disallowed_sites_are_not_seeds():
    every = {d for r in REGIONS["regions"] for d in seeds(r)}
    assert not every & NOT_RETRIED


def test_no_other_candidate_was_added_without_the_user_picking_it():
    every = {d for r in REGIONS["regions"] for d in seeds(r)}
    earlier = {"egun.de", "swisswaffen.com", "luckyshoot.eu", "rockislandauction.com"}
    picked_2026_10_16 = {"museum-arms.ru", "moscowarmsmuseum.ru", "swc.site", "militarymuseum.bg", "muzeumwp.pl",
                         "muzeum.miejskie.wroclaw.pl", "muzeumcl.cz", "muzeumtr.cz", "muzeumzbrani.sk", "mchistorical.org",
                         "renehild-tactical.ch", "dvidshub.net", "waralbum.ru", "kalashnikov.ru", "coltwroclaw.pl",
                         "armiebagagli.org",
                         "spartanat.com", "mod.gov.rs", "muzej.mod.gov.rs", "zastava-arms.rs", "waffenforum.ch", "forum.zemlyanka-v.ru", "starezbrane.cz", "zbrane.cz", "afg-defense.eu", "livebid.cz", "zib-militaria.de", "mareg.net",
                         "4komma5.de"}
    assert every == set().union(*CHOSEN.values()) | earlier | picked_2026_10_16


def test_routing_shares_sum_to_one_and_name_real_regions():
    for bloc, shares in REGIONS["routing"].items():
        assert sum(share for _, share in shares) == pytest.approx(1.0), bloc
        for region, share in shares:
            assert region in REGIONS["regions"] and share > 0, (bloc, region)
    assert {"pl"} <= {r for shares in REGIONS["routing"].values() for r, _ in shares}


def test_every_region_has_languages_engines_and_seed_list():
    for name, region in REGIONS["regions"].items():
        assert region["langs"] and region["engines"], name
        assert isinstance(region["seeds"], list), name
        for engine in region["engines"]:
            assert engine["provider"] == "searxng" and engine["language"].split("-")[0] in region["langs"], name


def test_no_credentials_or_contacts_in_the_bundled_data():
    text = DATA.read_text(encoding="utf-8").lower()
    for word in ("api_key", "apikey", "password", "token", "@gmail", "@protonmail", "mailto:"):
        assert word not in text, word


def test_no_seed_is_in_the_mainstream_group():
    """Mainstream sites are never queried (T27): not as seeds, not as listed sites."""
    from wrf import config
    from wrf.sites import is_mainstream

    sites = config.load_sites()
    for region in REGIONS["regions"].values():
        for seed in region.get("seeds", []):
            assert not is_mainstream(seed["domain"], sites), seed["domain"]
