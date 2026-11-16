"""Regional query planner (T14): bloc + budget -> an ordered list of search queries.

Eastern and western guns live on different parts of the web, so the query budget is split
across regions (shares in regions.toml [routing]); each region searches with its own engines,
language, local gun name and verified seed sites. Everything here is pure and offline and is
INTERNAL: nothing from it is shown in the UI or exposed as a CLI flag.

Order of the result (earlier entries survive a small budget):
  1. the plain gun name
  2. the user's high-priority sites (config/sites.toml)
  3. a few English detail queries ("close up", "receiver markings", ...)
  4. regional queries, split by the bloc's shares, round-robin across regions
  5. the user's remaining sites if budget is left
"""

from __future__ import annotations

import re

from wrf import attachments, config, launchers, magazines, query_plan, source_flags, source_sites, regions_direct, regions_home, search_name
from wrf.config import SiteList
from wrf.origin import Origin, bundled_table, has_cyrillic, load_regions, normalise, sr_latin  # noqa: F401  (re-exported: tests monkeypatch / import them here)
from wrf.regions_base import Query, allocate  # noqa: F401  (re-exported: callers and tests use regions.<name>)
from wrf.regions_cands import hyphenated, local_name, region_candidates  # noqa: F401
from wrf.regions_engines import ENGINE_ROTATION, GOOGLE, YANDEX, assign_engines, summary  # noqa: F401
from wrf.regions_seeds import (  # noqa: F401
    DEEP_QUERIES, MAX_GLOBAL_SEEDS, direct_limits, direct_seeds, global_picks, is_old, pick_global, seed_applies,
)
from wrf import words

_WORDS = words.load("regions")  # this module's word lists: data/words_regions.toml

DETAIL_SHARE = config.REGIONS_DETAIL_SHARE
HIGH_SITE_SHARE = config.REGIONS_HIGH_SITE_SHARE
_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}




# Names that are short or carry no gun word collide with other things (Stgw 57 = an IGBT transistor, PPK = a company, FAL = a word): for
# these
# the plan asks "<name> firearm" and "<name> <gun word in the home language>" and always gives the origin table's full name (Sturmgewehr 57)
# a slot.
_GUN_WORDS = set(_WORDS["gun_words"])
_NOT_NAMES = set(_WORDS["not_names"])
HOME_GUN_WORD = dict(_WORDS["home_gun_word"])


def is_ambiguous(gun: str) -> bool:
    """A short letters-only token (Stgw, PPK, FAL, SKS, PM) and no gun word in the name."""
    tokens = re.findall(r"[^\W\d_]+", gun.casefold())
    if any(t in _GUN_WORDS for t in tokens):
        return False
    words = [t for t in tokens if t not in _NOT_NAMES]
    # every word is short: no maker or long name (Walther, Zastava, Glock) to anchor it
    return bool(words) and all(len(t) <= 4 for t in words)


# a local view query ("pohled zepředu", "widok z przodu") finds buildings, churches and locomotives from Wikimedia unless it also says WHAT
# is seen (0.20.6, PPSh-41 run)
GUN_WORD = {k: tuple(v) for k, v in _WORDS["gun_word"].items()}


def with_gun_word(name: str, lang: str, gun: str) -> str:
    """The local name with a word for the weapon ("PPŠ-41 samopal pohled zepředu"), unless the name already says what it is (a type word in it)."""
    from wrf import rivals

    if lang not in GUN_WORD:
        return name
    smg_word, any_word = GUN_WORD[lang]
    kind = rivals.gun_type(gun)
    word = smg_word if kind == "smg" else any_word
    low = name.casefold()
    typed_already = any(w.casefold() in low for w in {smg_word, any_word, "pistole", "puška", "pistol", "pistolet", "пулемёт", "пулемет", "пистолет", "винтовка", "автомат", "karabin", "puska", "samopal", "gewehr", "fusil", "fucile", "fusile", "rifle", "oružje", "броня"})
    return name if typed_already else f"{name} {word}"


def view_queries(gun: str, origin: Origin | None, regions: dict, budget: int) -> list[Query]:
    """A few view-targeted queries ("<gun> front view", "<gun> top view", the same words in a region's language): the Orthos section needs
    straight front / rear / top photos, which a plain gun-name query rarely returns. an eighth of the queries (at least 1 English + 1 local), more in bigger searches."""
    terms = regions.get("view_terms", {})
    en = terms.get("en", [])
    total = max(2, budget // 8)  # an eighth of the queries, at least one English and one local
    n_en = min(len(en), (total + 1) // 2)
    n_local = min(4, total - n_en)
    out = [Query(f"{gun} {t}", kind="view") for t in en[:n_en]]
    order = [r for r in [home_region(origin, regions)] if r] + [r for r, _ in regions.get("routing", {}).get(origin.bloc if origin else "both", [])]
    done: set[str] = set()
    for r in order:
        reg = regions.get("regions", {}).get(r)
        lang = ((reg or {}).get("langs") or [None])[0]
        if reg is None or r in done or lang not in terms or lang == "en":
            continue
        done.add(r)
        out.append(Query(f"{with_gun_word(local_name(gun, reg, origin), lang, gun)} {terms[lang][0]}", language=lang, region=r, kind="view"))
        if len(done) >= n_local:
            break
    return out


def _forum_terms(regions: dict, region: dict) -> list[str]:
    """Forum-detail search words in the region's main language (empty if none are listed)."""
    lang = region["langs"][0] if region.get("langs") else None
    return list(regions.get("forum_terms", {}).get(lang, []))


HOME_SHARE = config.REGIONS_HOME_SHARE


def _launcher(gun: str, origin) -> bool:
    from wrf import launchers

    return launchers.find(gun, list(getattr(origin, "names", None) or [])) is not None


def home_region(origin: Origin | None, regions: dict) -> str | None:
    """The region whose language is the gun's home country's (regions.toml [country_region])."""
    code = (origin.country if origin else None) or ""
    for name, codes in regions.get("country_region", {}).items():
        if code.upper() in codes and name in regions.get("regions", {}):
            return name
    return None


def with_home(shares: list[tuple[str, float]], home: str | None, regions: dict) -> list[tuple[str, float]]:
    """The bloc split, but the home-country region always gets at least its share (others shrink)."""
    if not home:
        return shares
    want = float(regions["regions"][home].get("home_share", HOME_SHARE))
    total = sum(s for _, s in shares) or 1.0
    have = next((s for r, s in shares if r == home), 0.0) / total
    if have >= want:
        return shares
    others = [(r, s) for r, s in shares if r != home]
    rest = sum(s for _, s in others) or 1.0
    return [(home, want)] + [(r, s / rest * (1.0 - want)) for r, s in others]


def one_per_site(queries: list[Query]) -> list[Query]:
    """A site is asked once with the same words (0.21.2, note H: Rock Island was searched twice at Max, as a site query and as the US seed): the first one stays."""
    seen: set[tuple[str, str]] = set()
    out = []
    for q in queries:
        key = (q.site or "", q.text.casefold())
        if q.site and key in seen:
            continue
        seen.add(key)
        out.append(q)
    return out


def ensure_dumdum(queries: list[Query], gun: str, shares: list[tuple[str, float]], budget: int) -> list[Query]:
    """A plan that searches the Serbian region gets one more query, "<gun> DumDum", that can surface the thumbnails of the Serbian gun channel (channels.py)."""
    if budget < 20 or not any(r == "sr" for r, _ in shares) or any(q.kind == "dumdum" for q in queries):
        return queries
    q = Query(f"{gun} DumDum", region="sr", language="sr", kind="dumdum")
    if len(queries) < budget:
        return [*queries, q]
    for i in range(len(queries) - 1, 0, -1):
        if queries[i].kind == "forum" and queries[i].region != "sr":
            return [*queries[:i], q, *queries[i + 1:]]
    return queries


def with_balkan(shares: list[tuple[str, float]], origin: Origin | None, regions: dict) -> list[tuple[str, float]]:
    """Czech guns were popular in the Balkans (0.23, note T: CZ 75, CZ 83, vz. 58, Skorpion, CZ 52 ...): the Serbian / Croatian region gets at least 10 % of the regional budget."""
    if origin is None or "sr" not in regions.get("regions", {}):
        return shares
    if "zbrojovka" not in normalise(origin.manufacturer or "") and (origin.country or "").upper() not in ("CZ", "CS"):
        return shares
    have = next((s for r, s in shares if r == "sr"), 0.0) / (sum(s for _, s in shares) or 1.0)
    if have >= 0.10:
        return shares
    others = [(r, s) for r, s in shares if r != "sr"]
    rest = sum(s for _, s in others) or 1.0
    return [("sr", 0.10)] + [(r, s / rest * 0.90) for r, s in others]


def ensure_vk(queries: list[Query], cands: dict, origin: Origin | None, budget: int) -> list[Query]:
    """0.21.2 (note H): a Max-sized plan (30 queries or more) for an eastern or both-bloc gun always has at least one VK query (the region's slots were too few to give VK its share); it replaces the
    last forum / local query of a region other than the home region when the plan is full."""
    bloc = origin.bloc if origin else "both"
    if budget < 30 or bloc not in ("eastern", "both") or any(q.kind == "vk" for q in queries):
        return queries
    vk = next((q for r in ("ru", "uk", "bg") for q in cands.get(r, []) if q.kind == "vk"), None)
    if vk is None:
        return queries
    if len(queries) < budget:
        return [*queries, vk]
    for i in range(len(queries) - 1, 0, -1):
        if queries[i].kind in ("forum", "local") and queries[i].region not in ("ru",):
            return [*queries[:i], vk, *queries[i + 1:]]
    return queries


def plan(
    gun: str,
    origin: Origin | None,
    sites: SiteList,
    budget: int = config.MAX_QUERIES,
    regions: dict | None = None,
    learned: dict[str, list[str]] | None = None,
    muted: frozenset[str] = frozenset(),
    with_attachments: bool = False,
    searxng: bool = False,
) -> list[Query]:
    """Build the query list for one run; never longer than `budget` (at least 1)."""
    regions = regions if regions is not None else load_regions()
    budget = max(1, budget)
    att = getattr(origin, "attachment", None) if origin else None  # an attachment search (D4): its own query words, no gun words
    if att and attachments.is_weak(gun, att) and attachments.anchor(att):
        gun = f"{gun} {attachments.anchor(att)}"  # "Kobra" alone finds 3D printers: "Kobra sight"
    else:
        gun = search_name.for_origin(gun, origin)  # R18a: every query below uses the full name ("HK G3"), never the bare typed text ("g3")
    queries: list[Query] = [Query(gun, kind="plain")]
    # query styles under test (0.22, note C): the exact-name and the minus-words versions, added next to the plain query when their flags
    # are on
    if not att and budget >= 12:
        if source_flags.enabled("query_exact"):
            queries.append(Query(f'"{gun}"', kind="exact"))
        if source_flags.enabled("query_minus"):
            queries.append(Query(f"{gun} -airsoft -страйкбол -макет -replica -toy", kind="minus"))
    left = budget - len(queries)
    detail_terms = attachments.query_terms(att) if att else config.DETAIL_TERMS
    if launchers.find(gun, list(getattr(origin, "names", None) or [])) is not None:  # a launcher is not field-stripped (0.24.1, note W.4)
        detail_terms = [t for t in detail_terms if "strip" not in t.lower() and "disassembl" not in t.lower()]

    seeds_all = regions.get("global_seeds", [])
    # R18b: no engine "site:" query for a site that has a search page of its own (it is read there) or whose site query only brought other
    # sites' results (`muted`)
    no_engine = set(muted) | regions_direct.covered([s.domain for s in sites.sites] + regions_direct.seed_domains(regions, origin), regions)
    no_engine |= {g["domain"] for g in seeds_all if any(x in no_engine for x in [g["domain"], *g.get("also", [])])}
    # (2026-11-16) a modern gun: no museum or archive seeds (the FDP-9 run asked the Vienna museum and Russian antique shops)
    modern = source_sites.is_modern(origin)
    if modern:
        no_engine |= source_sites.historical_seeds(regions)
    ordered = sorted((s for s in sites.sites if s.domain not in no_engine), key=lambda s: _PRIORITY_ORDER[s.priority])
    high = [s for s in ordered if s.priority == "high"]
    rest = [s for s in ordered if s.priority != "high"]

    n_high = min(len(high), left, max(1, int(left * HIGH_SITE_SHARE)) if high else 0)
    queries += [Query(gun, site=s.domain, kind="site") for s in high[:n_high]]
    left -= n_high

    # a short name collides with other things: also ask with a gun word (one slot, two with room)
    if not att and is_ambiguous(gun) and budget >= 8:
        home_lang = (regions.get("regions", {}).get(home_region(origin, regions) or "", {}).get("langs") or [None])[0]
        words = ["firearm"] + ([HOME_GUN_WORD[home_lang]] if home_lang in HOME_GUN_WORD and budget >= 12 else [])
        queries += [Query(f"{gun} {w}", kind="variant") for w in words]
        left -= len(words)

    # straight views for the Orthos section: English ones, then one in the language of a region (the gun's home first)
    if budget >= 10 and not att:
        views = view_queries(gun, origin, regions, budget)
        queries += views
        left -= len(views)
    old = is_old(origin)
    # era routing (G3): museums and archives with historical material come before the detail queries and are more of them
    if old and left >= 4:
        hist = global_picks(gun, origin, seeds_all, old, config.HISTORICAL_GLOBAL, historical=True, skip=no_engine, deep=budget >= DEEP_QUERIES)
        # at least 3, so the share is larger than the 2 museum seeds a normal run has even at 12 queries
        n_hist = min(len(hist), max(3, left // 2))
        queries += [Query(gun, site=g["domain"], kind="seed") for g in hist[:n_hist]]
        left -= n_hist
    # a gun board with "Include attachments" (R8): also look for the attachments typical for this gun (PSO-1 on the SVD)
    if not att and with_attachments and budget >= 8 and left >= 3:
        typ = [Query(f"{gun} {e['n'][0]}", kind="attachment") for e in attachments.typical(gun, 2 if budget >= 16 else 1)]
        queries += typ
        left -= len(typ)
    n_detail = min(len(detail_terms), left, max(1, round(budget * DETAIL_SHARE)) if left >= 3 else 0)
    # R39: a magazine query in English and one in the home language, out of the detail queries' share (the rest of the plan stays as it was)
    if not att and budget >= 10 and left >= 4 and magazines.feed_kind(gun, origin) != "none":
        mags = magazines.queries(gun, origin, regions, home_region(origin, regions), local_name)
        # (a launcher's ammunition queries - 0.24.4 - get their own allowance)
        mags = mags[: max(1, n_detail - 1)] if not _launcher(gun, origin) else mags[:5]
        queries += mags
        left -= len(mags)
        n_detail = max(1, n_detail - len(mags))
    queries += [Query(f"{gun} {t}", kind="detail") for t in detail_terms[:n_detail]]
    left -= n_detail
    already = {q.site for q in queries if q.kind == "seed"} | no_engine
    verified_global = global_picks(gun, origin, seeds_all, old, MAX_GLOBAL_SEEDS, skip=already, deep=budget >= DEEP_QUERIES)
    n_global = min(len(verified_global), left) if left >= 4 else 0  # museums: after the detail queries
    queries += [Query(gun, site=g["domain"], kind="seed") for g in verified_global[:n_global]]
    left -= n_global
    # a short-code gun (KS-23): its variant "Strzelba KS-23" is the code plus a type word that finds every shotgun
    strict_code = bool((bundled_table().find(gun) or {}).get("gunword"))
    # (0.24.2: "Strzelba KS-23" is the code plus a type word that finds every shotgun; never a bare "PPSh": it finds pumps, saws and plasma
    # cutters)
    # (2026-11-16) a name the table says is always searched (`also_search`: "ZEV FDP" for the Magpul FDP-9) is asked as it is
    also = {v.casefold() for v in ((bundled_table().find(gun) or {}).get("also_search") or [])}
    variants = [
        v for v in (origin.variants if origin else [])
        if v.casefold() != gun.casefold() and (v.casefold() in also or (
            not search_name.is_bare(v) and not search_name.lost_model(v, gun)
            and not (strict_code and search_name.strip_type_words(v) == search_name.strip_type_words(gun))))
    ]
    # other names of the same gun, when there is room: two, and four in a big search (the FDP-9 run asked one name of five)
    n_var = min(len(variants), 0 if left < 5 else 1 if left < 8 else 2 if budget < DEEP_QUERIES else 4)
    # (0.24.1: a mere respelling of the name carries a gun word)
    queries += [Query(f"{v} firearm" if search_name.respelling(v, gun) else v, kind="variant") for v in variants[:n_var]]
    left -= n_var

    # regional slots: reserve the leftover user sites only when they would otherwise be starved
    shares = regions.get("routing", {}).get((origin.bloc if origin else "both"), None) \
        or regions.get("routing", {}).get("both", [])
    shares = [(r, s) for r, s in shares if r in regions.get("regions", {})]
    home = home_region(origin, regions)
    shares = with_balkan(with_home(shares, home, regions), origin, regions)
    # the source sites of each region that fit the gun join its seeds (more of them at home and in a big search); a modern gun asks the sites
    # learned in earlier runs only at home; a western gun gets one VK query at most
    n_home, n_other = (8, 2) if budget >= DEEP_QUERIES else (3, 1)
    cands = {
        r: region_candidates(r, r, regions["regions"][r], gun, origin, None if (modern and r != home) else (learned or {}).get(r),
                             _forum_terms(regions, regions["regions"][r]), home=(r == home), old=old, skip=no_engine,
                             more_seeds=None if att else source_sites.region_seeds(gun, origin, regions, r, home, n_home if r == home else n_other, no_engine))
        for r, _ in shares
    }
    if origin and origin.bloc == "western":
        cands = {r: source_sites.one_vk(c) for r, c in cands.items()}
    slots = allocate(left, shares)
    if home in slots and slots[home] < 2 <= left:  # the home region gets its seed AND its local-engine query
        donor = max((r for r in slots if r != home), key=lambda r: slots[r], default=None)
        if donor and slots[donor] > 1:
            slots[donor] -= 1
            slots[home] += 1
    chosen: dict[str, list[Query]] = {r: cands[r][: slots[r]] for r, _ in shares}
    # G2: a region with VK words gives VK its share of the slots (at least one when it has four or more, so a small budget keeps its local
    # query, seed and forum query), taken from the end
    for r, picked in chosen.items():
        share = float(regions["regions"][r].get("vk_share", 0.25)) if regions["regions"][r].get("vk_terms") else 0.0
        if share and len(picked) >= 4:
            want = max(1, round(len(picked) * share)) - sum(1 for q in picked if q.kind == "vk")
            extra = [q for q in cands[r] if q.kind == "vk" and q not in picked][: max(0, want)]
            for k, q in enumerate(extra):
                picked[len(picked) - 1 - k] = q
    # slots a region cannot fill (few seeds/engines) go to regions that still have candidates
    spare = sum(slots[r] - len(chosen[r]) for r, _ in shares)
    for r, _ in shares:
        if spare <= 0:
            break
        extra = cands[r][len(chosen[r]): len(chosen[r]) + spare]
        chosen[r] += extra
        spare -= len(extra)
    # round-robin so a short budget still touches every region
    depth = max((len(v) for v in chosen.values()), default=0)
    seen = {(q.text, q.site, q.engines, q.language) for q in queries}
    for i in range(depth):
        for r, _ in shares:
            if i < len(chosen[r]):
                q = chosen[r][i]
                key = (q.text, q.site, q.engines, q.language)
                if key not in seen and len(queries) < budget:
                    seen.add(key)
                    queries.append(q)

    queries = regions_home.ensure(queries, cands, home, regions, budget)
    queries = ensure_vk(queries, cands, origin, budget)
    queries = ensure_dumdum(queries, gun, shares, budget)
    for s in rest:  # whatever budget is left goes to the user's other sites
        if len(queries) >= budget:
            break
        queries.append(Query(gun, site=s.domain, kind="site"))
    queries = one_per_site(queries)
    if att:
        queries = attachments.keep_maker(queries, att)
    queries = assign_engines(query_plan.trim(queries[:budget], deep=budget >= DEEP_QUERIES), origin.bloc if origin else "both")
    if searxng and not att:  # on top of the plan: the sites only the buyer's own SearXNG is asked about (source_sites.toml [searxng])
        asked = {q.site for q in queries if q.site}
        queries += source_sites.searxng_queries(gun, origin, regions, home, budget, set(no_engine) | asked)
    return queries
