"""Hijacked domains: a site that changed hands and now serves spam is never queried (spam.py, blocklist, learning guard, seedcheck, the run)."""

import json

import pytest

from wrf import blocklist, config, direct, guard, learned, origin, pipeline, seedcheck, spam
from wrf.config import Site, SiteList
from wrf.models import Candidate

SITES = SiteList(sites=[Site("listed.example", "high")], mainstream=["pinterest.*"])
SEEDS = learned.all_seeds(origin.load_regions())


def page(title="", lang="en", h=(), desc=""):
    heads = "".join(f"<h2>{x}</h2>" for x in h)
    return f'<html lang="{lang}"><head><title>{title}</title><meta name="description" content="{desc}"></head><body>{heads}</body></html>'


SPAM = {
    "fashion (mosin-nagant.net)": (page("mosin-nagant.net - Découvrez les pièces essentielles pour un look branché", "fr-FR", ["Créer votre propre veste pour un pantalon large", "Les robes longues de soirée"]), ["ru", "en"]),
    "betting": (page("Parimatch - ставки на спорт та казино", "uk", []), ["uk"]),
    "casino": (page("Best online casino 2026 - slots and jackpot", "en", []), None),
    "loans": (page("Payday loans online - instant loans", "en", []), None),
    "pharmacy": (page("Online pharmacy: viagra, cialis", "en", []), None),
    "dating": (page("Dating site - meet singles", "en", []), None),
    "spanish casino": (page("Casino online y tragamonedas", "es", []), None),
    "unrelated and foreign": (page("Beste Kaffeeröster", "de", []), ["cs"]),
}
LEGIT = {
    "auction house": (page("Bonhams : Home", "en", ["The Marsh Collection"]), None),
    "aggregator": (page("Discover Europe’s digital cultural heritage | Europeana", "en", []), None),
    "forum": (page("LugerForum Discussion Forums", "", []), None),
    "italian auction": (page("Czerny’s — Casa d’aste di armi antiche, armature e militaria", "it", []), None),
    "slovak museum in the Czech region": (page("Home - Múzeum zbraní", "sk-SK", ["Colt Model 1902"]), ["cs", "en"]),
    "tactical shop that also sells clothes": (page("Optics, bows, crossbows, airsoft & outdoor gear | AFG-defense.eu", "en", ["Backpacks", "clothing", "jacket", "Pistol"]), ["cs", "en"]),
    "dress rifle": (page("Dress rifle with sling - US M1 Garand", "en", []), None),
    "a plain unrelated title in the right language": (page("Home", "en", []), ["en"]),
}


@pytest.mark.parametrize("name", list(SPAM))
def test_spam_pages_are_hijacked(name):
    html, langs = SPAM[name]
    assert (spam.hijack_reason(html, langs, "example.com") or "").startswith("hijacked"), name


@pytest.mark.parametrize("name", list(LEGIT))
def test_real_sites_are_not(name):
    html, langs = LEGIT[name]
    assert spam.hijack_reason(html, langs, "example.com") is None, name


def test_the_known_hijacked_domains_are_blocked_everywhere_and_runtime_ones_too():
    bl = blocklist.load()
    for host in ("mosin-nagant.net", "www.mosin-nagant.net", "fort.vn.ua", "parimatch.fort.vn.ua"):
        assert blocklist.check(Candidate(f"https://{host}/a.jpg", f"https://{host}/p", host, 900, 600, "t"), bl) == blocklist.HIJACKED, host
    assert "mosin-nagant.net" not in {g["domain"] for g in origin.load_regions()["global_seeds"]}
    extra = bl.with_hijacked(["spammy.example"])
    assert blocklist.check(Candidate("https://cdn.spammy.example/a.jpg", "https://spammy.example/p", "spammy.example", 9, 9, "t"), extra) == blocklist.HIJACKED
    assert blocklist.check(Candidate("https://spammy.example/a.jpg", "https://spammy.example/p", "spammy.example", 9, 9, "t"), bl) is None


def test_the_learning_guard_blocks_a_hijacked_domain_in_its_region_language():
    store = learned.Store({"cz": {"koupil.example": {"score": 0.7, "runs": 2, "pages": ["https://koupil.example/a"]}, "dobry.example": {"score": 0.6, "runs": 2, "pages": ["https://dobry.example/a"]}}})
    pages = {"https://koupil.example/a": page("Rifle photos", "cs"), "https://koupil.example/": page("Online casino a sázky - jackpot", "cs"),
             "https://dobry.example/a": page("Puška vz. 58", "cs"), "https://dobry.example/": page("Sbírka zbraní", "cs")}
    out, blocked = guard.vet(store, SITES, SEEDS, fetch=lambda u: pages[u])
    assert blocked["koupil.example"].startswith("hijacked") and out.blocked["koupil.example"].startswith("hijacked")
    assert out["cz"]["dobry.example"]["checked"] is True


def test_seedcheck_reads_each_seed_once_per_release_and_never_blocks_for_a_network_error(tmp_path):
    regions = {"regions": {"ru": {"langs": ["ru", "en"], "seeds": [{"domain": "ok.example", "verified": True}, {"domain": "spam.example", "verified": True}]}},
               "global_seeds": [{"domain": "down.example", "verified": True}, {"domain": "closed.example", "verified": True}]}
    pages = {"https://ok.example/": page("Оружие и коллекции", "ru"), "https://spam.example/": page("Платья и куртки - женская одежда", "fr"),
             "https://down.example/": None, "https://closed.example/": guard.DISALLOWED}
    seen = []

    def fetch(url):
        seen.append(url)
        return pages[url]

    path = tmp_path / "seed_check.json"
    domains = seedcheck.all_seed_domains(regions)
    assert domains == ["ok.example", "spam.example", "down.example", "closed.example"]
    bad = seedcheck.vet(domains, regions, path, fetch=fetch, ver="0.9.0")
    assert set(bad) == {"spam.example"} and bad["spam.example"].startswith("hijacked")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == "0.9.0" and data["checked"]["ok.example"] == "ok" and data["checked"]["closed.example"] == "ok" and "down.example" not in data["checked"]
    seen.clear()
    assert set(seedcheck.vet(domains, regions, path, fetch=fetch, ver="0.9.0")) == {"spam.example"}
    assert seen == ["https://down.example/"]  # only the unreadable one is tried again; the rest come from the cache
    seen.clear()
    seedcheck.vet(domains, regions, path, fetch=fetch, ver="0.10.0")
    assert len(seen) == 4  # a new release: every seed is read again


def test_a_hijacked_seed_is_never_queried_in_a_run(tmp_path, monkeypatch):
    monkeypatch.setattr(seedcheck, "vet", lambda domains, regions, path, fetch=None, **kw: {d: "hijacked: spam words: casino" for d in domains if d == "digitaltmuseum.org"})
    monkeypatch.setattr(direct, "run", lambda *a, **k: ([], []))  # (no network in a test)
    queries = []

    class P:
        name = "builtin"

        def search(self, query, site=None, limit=50, **kw):
            queries.append((query, site))
            return []

        def usable(self):
            return True

        def health(self):
            return {}

    report = pipeline.run("Kar98k", P(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", board_size=24, learned_path=tmp_path / "l.json")
    assert report.hijacked == {"digitaltmuseum.org": "hijacked: spam words: casino"}
    assert not [q for q in queries if q[1] == "digitaltmuseum.org"] and any(q[1] for q in queries)  # its queries are gone, the others stay
