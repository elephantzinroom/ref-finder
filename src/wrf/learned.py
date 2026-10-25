"""Learned sites (T15): remember which domains gave good images, per region, and use them.

After each run, every domain that put images on the board gets a score for the region whose
query found it. Next time a region searches, its best-scoring learned domains are queried like
seeds. Scores decay every run so stale domains fade out; seeds are never stored or removed.
Stored locally only (cache/learned_sites.json); nothing is sent anywhere.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field  # noqa: F401
from pathlib import Path

from wrf import blocklist
from wrf.config import SiteList
from wrf.models import Candidate, ImageRecord
from wrf.sites import is_mainstream, normalise

VERSION = 1
DECAY = 0.9  # every stored score is multiplied by this on each run
BLEND = 0.5  # weight of the new observation when a domain was already known
CONFIDENCE = 0.6  # n kept images -> confidence 1 - CONFIDENCE**n (1 image = 0.4, 3 = 0.78)
DROP_BELOW = 0.05  # entries that decayed below this are forgotten
USE_MIN = 0.38  # needed before a learned domain is queried: one image never (unless ~perfect),
#                 two decent ones (mean >= 0.6) yes, three modest ones (mean >= 0.5) yes
PER_REGION = 3  # at most this many learned domains per region
MAX_PAGES = 3  # sample pages remembered per domain for the guard (guard.py)

# Platforms and aggregators are results, never "sources" worth a query of their own.
NOT_SOURCES = (
    "youtube.com", "youtu.be", "facebook.com", "instagram.com", "vk.com", "vk.ru", "vkvideo.ru", "ok.ru", "twitter.com", "x.com",
    "tiktok.com", "t.me", "tumblr.com", "google.com", "bing.com", "yandex.ru", "yandex.com", "dzen.ru",
    "livejournal.com", "quora.com", "linkedin.com", "ebay.com", "amazon.com", "aliexpress.com", "patents.google.com", "web.archive.org",
)

_TLD_REGION = {
    **dict.fromkeys(("ru", "su", "by", "ua", "kz", "xn--p1ai"), "ru"),
    **dict.fromkeys(("cz", "sk"), "cz"),
    "pl": "pl",
    **dict.fromkeys(("de", "at", "ch", "li"), "dach"),
}


def region_from_domain(domain: str) -> str:
    """Fallback region for results found by a global query: by country domain, else 'us'."""
    tld = domain.lower().rsplit(".", 1)[-1]
    return _TLD_REGION.get(tld, "us")


def region_of(candidate: Candidate) -> str:
    return candidate.region or region_from_domain(candidate.domain)


class Store(dict):
    """{region: {domain: {"score", "runs", "checked"?, "pages"?}}} plus `.blocked`.

    `blocked` maps domains that tripped the guard (airsoft/replica/game text on their pages) to
    the reason; those are never learned and their images are dropped in later runs. Behaves like
    a plain dict for the regions, so existing code keeps working.
    """

    blocked: dict[str, str]

    def __init__(self, regions=None, blocked=None):
        super().__init__(regions or {})
        self.blocked = dict(blocked or {})


def _entry(v: dict) -> dict:
    out = {"score": float(v["score"]), "runs": int(v.get("runs", 1))}
    if v.get("checked"):
        out["checked"] = True
    if v.get("pages"):
        out["pages"] = [str(u) for u in v["pages"]][:MAX_PAGES]
    return out


def _is_game_domain(domain: str) -> bool:
    """A domain of the video-game / 3D-render block list ([blocked.games] domains, e.g. artstation.com): never kept in the learned store, even if an
    older file or a hand edit has it."""
    probe = Candidate("", f"https://{normalise(domain)}/", normalise(domain), None, None, "learn")
    return blocklist.check(probe) == blocklist.GAME_DOMAIN


def load(path: Path) -> Store:
    """Missing or broken file -> an empty store."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        regions = {r: {d: _entry(v) for d, v in doms.items() if not _is_game_domain(d)} for r, doms in data.get("regions", {}).items()}
        blocked = {str(d): str(why) for d, why in data.get("blocked", {}).items()}
        return Store(regions, blocked)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return Store()


def save(store: dict[str, dict[str, dict]], path: Path) -> None:
    payload = {"version": VERSION, "regions": dict(store), "blocked": getattr(store, "blocked", {})}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def eligible(
    domain: str,
    sites: SiteList,
    seeds: set[str],
    bl: blocklist.Blocklist | None = None,
    blocked: dict | set = frozenset(),
) -> bool:
    """Only domains that are not already known, not mainstream, and not blocked are learned."""
    d = normalise(domain)
    if not d or "." not in d:
        return False
    if d in blocked or any(d.endswith("." + b) for b in blocked):
        return False  # the guard found airsoft/replica/game text on its pages
    if any(d == s or d.endswith("." + s) for s in seeds):
        return False
    if any(d == s.domain or d.endswith("." + s.domain) for s in sites.sites):
        return False
    if is_mainstream(d, sites):
        return False
    if any(d == p or d.endswith("." + p) for p in NOT_SOURCES):
        return False
    probe = Candidate("", f"https://{d}/", d, None, None, "learn")
    return blocklist.check(probe, bl) is None


def observe(
    store: dict[str, dict[str, dict]],
    placed: list[ImageRecord],
    sites: SiteList,
    seeds: set[str] = frozenset(),
) -> dict[str, dict[str, dict]]:
    """Return the store after one run: decay everything, then fold in this run's domains."""
    blocked = getattr(store, "blocked", {})
    out: dict[str, dict[str, dict]] = {
        r: {d: {**v, "score": v["score"] * DECAY} for d, v in doms.items()} for r, doms in store.items()
    }
    seen: dict[tuple[str, str], list[float]] = {}
    pages: dict[tuple[str, str], list[str]] = {}
    for rec in placed:
        if rec.placement is None:
            continue
        domain = normalise(rec.candidate.domain)
        if not eligible(domain, sites, set(seeds), blocked=blocked):
            continue
        key = (region_of(rec.candidate), domain)
        seen.setdefault(key, []).append(rec.placement.score)
        if rec.candidate.page_url and rec.candidate.page_url not in pages.setdefault(key, []):
            pages[key].append(rec.candidate.page_url)
    for (region, domain), scores in seen.items():
        value = (sum(scores) / len(scores)) * (1.0 - CONFIDENCE ** len(scores))
        entry = out.setdefault(region, {}).get(domain)
        if entry is None:
            entry = out[region][domain] = {"score": value, "runs": 1}
        else:
            entry["score"] = (1.0 - BLEND) * entry["score"] + BLEND * value
            entry["runs"] += 1
        merged = list(dict.fromkeys(entry.get("pages", []) + pages.get((region, domain), [])))[:MAX_PAGES]
        if merged:
            entry["pages"] = merged
    kept = Store(blocked=blocked)
    for r, doms in out.items():
        good = {d: {**v, "score": round(v["score"], 4)} for d, v in doms.items() if v["score"] >= DROP_BELOW}
        if good:
            kept[r] = good
    return kept


def pending(store: dict, sites: SiteList, seeds: set[str] = frozenset()) -> list[tuple[str, str, dict]]:
    """(region, domain, entry) for domains that reached USE_MIN but were not vetted yet."""
    blocked = getattr(store, "blocked", {})
    out = []
    for region, doms in store.items():
        for domain, v in doms.items():
            if v["score"] >= USE_MIN and not v.get("checked") and eligible(domain, sites, set(seeds), blocked=blocked):
                out.append((region, domain, v))
    return sorted(out, key=lambda t: -t[2]["score"])


def block(store: Store, domain: str, reason: str) -> None:
    """Forget a domain everywhere and remember not to learn (or accept images from) it again."""
    for region in list(store):
        store[region].pop(domain, None)
        if not store[region]:
            del store[region]
    store.blocked[domain] = reason


def suggestions(
    store: dict[str, dict[str, dict]], sites: SiteList, seeds: set[str] = frozenset()
) -> dict[str, list[str]]:
    """{region: best learned domains, highest score first}.

    Only domains at or above USE_MIN that also passed the guard (`checked`): a good score alone
    never earns a query.
    """
    blocked = getattr(store, "blocked", {})
    out: dict[str, list[str]] = {}
    for region, doms in store.items():
        ranked = sorted(
            ((v["score"], d) for d, v in doms.items() if v["score"] >= USE_MIN and v.get("checked")),
            key=lambda t: (-t[0], t[1]),
        )
        picked = [d for _, d in ranked if eligible(d, sites, set(seeds), blocked=blocked)][:PER_REGION]
        if picked:
            out[region] = picked
    return out


def all_seeds(regions: dict) -> set[str]:
    """Verified seed domains of every region, plus the global ones (museums) and their sister domains."""
    out = {s["domain"] for r in regions.get("regions", {}).values() for s in r.get("seeds", [])}
    for g in regions.get("global_seeds", []):
        out |= {g["domain"], *g.get("also", [])}
    return out


def is_seed(domain: str, seeds: set[str]) -> bool:
    d = normalise(domain)
    return any(d == s or d.endswith("." + s) for s in seeds)

