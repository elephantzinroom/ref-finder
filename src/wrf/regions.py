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
from dataclasses import dataclass, replace

from wrf import attachments, config
from wrf.config import SiteList
from wrf.origin import Origin, has_cyrillic, load_regions, normalise, sr_latin

DETAIL_SHARE = 0.30  # of the budget, at least one query when there is room
HIGH_SITE_SHARE = 0.25  # at most this share of the remaining budget goes to the user's top sites
_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class Query:
    text: str
    site: str | None = None
    engines: str | None = None  # SearXNG engine list for this query (None = provider default)
    language: str | None = None
    region: str = ""  # "" for the global (non-regional) queries
    kind: str = "plain"  # plain | site | detail | local | seed


def allocate(total: int, shares: list[tuple[str, float]]) -> dict[str, int]:
    """Split `total` slots by share with the largest-remainder method (sum is exactly total)."""
    if total <= 0 or not shares:
        return {name: 0 for name, _ in shares}
    weight = sum(s for _, s in shares) or 1.0
    exact = {name: total * s / weight for name, s in shares}
    out = {name: int(v) for name, v in exact.items()}
    leftover = total - sum(out.values())
    # biggest fractional part first; ties keep routing order (earlier = more important)
    order = sorted(exact, key=lambda n: (-(exact[n] - out[n]), [x for x, _ in shares].index(n)))
    for name in order[:leftover]:
        out[name] += 1
    return out


_CYR_NUMBER = re.compile(r"([А-Яа-яЁё]{2,})(\d)")


# Names that are short or carry no gun word collide with other things (Stgw 57 = an IGBT transistor, PPK = a company, FAL = a word): for these
# the plan asks "<name> firearm" and "<name> <gun word in the home language>" and always gives the origin table's full name (Sturmgewehr 57) a slot.
_GUN_WORDS = {"rifle", "pistol", "gun", "carbine", "revolver", "shotgun", "smg", "firearm", "gewehr", "pistole", "karabiner", "flinte", "maschinenpistole",
              "винтовка", "автомат", "пистолет", "карабин", "револьвер", "ружье", "ружьё", "пулемет", "пулемёт", "fusil", "pistolet", "carabine",
              "fucile", "pistola", "escopeta", "puska", "pušk", "puška", "zbraň", "broń", "karabin"}
_NOT_NAMES = {"gen", "mk", "mod", "model", "type", "no", "mkii", "mkiii", "version", "ver"}
HOME_GUN_WORD = {"de": "Gewehr", "ru": "оружие", "cs": "zbraň", "pl": "broń", "fr": "arme", "it": "arma", "es": "arma", "pt": "arma", "sv": "gevär",
                 "hu": "fegyver", "uk": "зброя", "hr": "oružje"}


def is_ambiguous(gun: str) -> bool:
    """A short letters-only token (Stgw, PPK, FAL, SKS, PM) and no gun word in the name."""
    tokens = re.findall(r"[^\W\d_]+", gun.casefold())
    if any(t in _GUN_WORDS for t in tokens):
        return False
    words = [t for t in tokens if t not in _NOT_NAMES]
    return bool(words) and all(len(t) <= 4 for t in words)  # every word is short: no maker or long name (Walther, Zastava, Glock) to anchor it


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
        out.append(Query(f"{local_name(gun, reg, origin)} {terms[lang][0]}", language=lang, region=r, kind="view"))
        if len(done) >= n_local:
            break
    return out


def hyphenated(text: str) -> str | None:
    """'АК74' -> 'АК-74' (a Cyrillic model name written without its hyphen); None when there is nothing to change."""
    if not has_cyrillic(text):
        return None
    out = _CYR_NUMBER.sub(lambda m: m.group(1) + "-" + m.group(2), text)
    return out if out != text else None


def local_name(gun: str, region: dict, origin: Origin | None) -> str:
    """The gun's name in the region's first language that the table has a name for (else `gun`)."""
    if origin is None:
        return gun
    return next((origin.labels[lang] for lang in region.get("langs", []) if lang in origin.labels), gun)


def region_candidates(
    name: str,
    region_name: str,
    region: dict,
    gun: str,
    origin: Origin | None,
    learned: list[str] | None = None,
    forum_terms: list[str] | None = None,
    home: bool = False,
    old: bool = False,
) -> list[Query]:
    """All queries a region could run, best first.

    The first regional engine searched by the local name comes first (it is what finds the
    region's own web, e.g. Yandex for ru), then the verified seed sites, then domains learned
    from earlier runs (T15, never duplicating a seed), then any further engine variants.
    Forum-style detail queries in the region's language (photo thread, field strip, markings ...)
    come after the first seed; further terms only when budget is left over.
    """
    text = local_name(gun, region, origin)
    cyr = None
    if "sr-cyrl" in region.get("langs", []) and origin:  # Serbian: a Latin query AND a Cyrillic one
        raw = origin.labels.get("sr") or ""
        cyr = origin.labels.get("sr-cyrl") or (raw if has_cyrillic(raw) else None)
        if cyr and has_cyrillic(text):
            text = sr_latin(text)
    lang = region["langs"][0] if region.get("langs") else None
    terms = list(forum_terms or [])
    # The engines ignore the language setting, so the query TEXT carries the language: every local-engine query is the local
    # name plus one of the language's detail words (a bare name would often repeat the English query, e.g. Glock 17 in German).
    # Site-restricted seed queries stay bare (the site already narrows them); forum queries get the words left over.
    engines = region.get("engines", [])
    words = [f" {terms[k % len(terms)]}" if terms else "" for k in range(len(engines))]
    terms = terms[len(engines):]
    local = [
        Query(text + w, engines=e.get("engines"), language=e.get("language"), region=region_name, kind="local")
        for e, w in zip(engines, words)
    ]
    hy = hyphenated(text)
    if hy and local:  # the table has 'АК74': people also write 'АК-74', and the engines treat them as different queries
        allwords = list(forum_terms or [])
        word2 = f" {allwords[1] if len(allwords) > 1 else allwords[0]}" if allwords else ""  # a different detail word than the first query
        local.insert(1, Query(hy + word2, engines=engines[0].get("engines"), language=engines[0].get("language"),
                              region=region_name, kind="local"))
    if cyr and cyr != text and local:
        cyr_word = next((t for t in (forum_terms or []) if has_cyrillic(t)), "")
        local.insert(1, Query(f"{cyr} {cyr_word}".strip(), engines="yandex images", language="sr", region=region_name, kind="local"))
    region_seeds = [s for s in region.get("seeds", []) if s.get("verified")]
    if old:  # era routing (G3): this region's historical sources first
        region_seeds.sort(key=lambda s: 0 if s.get("historical") else 1)
    seeds = [Query(text, site=s["domain"], language=lang, region=region_name, kind="seed") for s in region_seeds]
    seed_domains = {s.site for s in seeds}
    picked = [
        Query(text, site=d, language=lang, region=region_name, kind="learned")
        for d in (learned or [])
        if d not in seed_domains
    ]
    forum = [
        Query(f"{text} {t}", language=lang, region=region_name, kind="forum") for t in terms
    ]
    head = 2 if hy else 1  # the hyphenated Cyrillic form is asked right after the first local query
    if home:  # the gun's home country: its best verified site first (swisswaffen for Swiss guns)
        order = seeds[:1] + local[:head] + forum[:1] + seeds[1:] + picked + local[head:] + forum[1:]
    else:
        order = local[:head] + seeds[:1] + forum[:1] + seeds[1:] + picked + local[head:] + forum[1:]
    vk_terms = region.get("vk_terms") or []
    if vk_terms:  # G2: the VK queries ("<name> фото vk.com") come last in the candidates; plan() gives them their share of the region's slots
        order += [Query(f"{text} {t}", site="vk.com", engines=engines[0].get("engines") if engines else None, language=lang, region=region_name, kind="vk") for t in vk_terms]
    return order


MAX_GLOBAL_SEEDS = 2  # museum seeds searched per run: the first one always, the others rotate with the gun


def pick_global(gun: str, seeds: list[dict], count: int = MAX_GLOBAL_SEEDS) -> list[dict]:
    """The first global seed plus the next ones in a rotation that depends on the gun name, so every
    museum gets its turn across guns while one run spends at most `count` queries on them."""
    if len(seeds) <= count:
        return seeds
    first, rest = seeds[0], seeds[1:]
    start = sum(ord(c) for c in gun.lower()) % len(rest)
    rotated = rest[start:] + rest[:start]
    return [first] + rotated[: count - 1]


def seed_applies(seed: dict, gun: str, origin: Origin | None, old: bool) -> bool:
    """A global seed is searched for this gun: `only_old` seeds (antique-arms auctions, aggregators) only for guns before config.ERA_YEAR; `only_for`
    seeds (a model forum) only when the typed name, its other names or its local names contain one of the words."""
    if seed.get("only_old") and not old:
        return False
    terms = seed.get("only_for")
    if not terms:
        return True
    text = " ".join(normalise(x) for x in [gun, *(origin.variants if origin else []), *((origin.labels or {}).values() if origin else [])])
    return any(normalise(t) in text for t in terms)


DEEP_QUERIES = 24  # seeds that only an engine can reach (no search page of their own) cost queries and gave no pictures at 12: only from this budget


def direct_seeds(gun: str, origin: Origin | None, regions: dict, old: bool) -> dict[str, str]:
    """{domain: the site's own search page} of the seeds searched on their OWN search page for this gun (robots.txt and delays honoured by the page
    fetcher): the engines do not return these sites' pictures. Model forums for their model; the others only for guns before config.ERA_YEAR."""
    picks = [g for g in regions.get("global_seeds", []) if g.get("verified") and g.get("direct") and seed_applies(g, gun, origin, old) and (old or g.get("only_for"))]
    picks.sort(key=lambda g: bool(g.get("low")))  # low-priority seeds (Cody) are read last
    return {g["domain"]: g["direct"] for g in picks}


def direct_limits(regions: dict) -> dict[str, int]:
    """{domain: item pages to read} for the seeds that ask for fewer than the usual number (low priority)."""
    return {g["domain"]: int(g["direct_items"]) for g in regions.get("global_seeds", []) if g.get("direct_items")}


def global_picks(gun: str, origin: Origin | None, seeds: list[dict], old: bool, count: int, *, historical: bool = False, skip: set[str] = frozenset(),
                 deep: bool = True) -> list[dict]:
    """The global seeds searched by an ENGINE query: the model forum of this gun first (Luger), then the old-gun auctions, then the rotation of the general
    museums. Seeds with a search page of their own (`direct`) are read there instead; engine-only auctions and forums only in a deep search."""
    ok = [g for g in seeds if g.get("verified") and g["domain"] not in skip and not g.get("direct") and (g.get("historical") or not historical)
          and seed_applies(g, gun, origin, old) and (deep or not (g.get("only_old") or g.get("only_for")))]
    specific = [g for g in ok if g.get("only_for")]
    olds = [g for g in ok if g.get("only_old")]  # the antique-arms auctions / aggregators: two of them per old gun, a different pair for different guns
    start = sum(ord(c) for c in gun.lower())
    olds = [olds[(start + i) % len(olds)] for i in range(min(2, len(olds)))] if olds else []
    general = [g for g in ok if not g.get("only_for") and not g.get("only_old")]
    return specific + olds + pick_global(gun, general, max(1, count - len(specific) - len(olds)))


def is_old(origin: Origin | None) -> bool:
    """A gun designed before config.ERA_YEAR (Wikidata year known): the historical sources get a larger share (G3)."""
    return bool(origin and getattr(origin, "year", None) and origin.year < config.ERA_YEAR)


def _forum_terms(regions: dict, region: dict) -> list[str]:
    """Forum-detail search words in the region's main language (empty if none are listed)."""
    lang = region["langs"][0] if region.get("langs") else None
    return list(regions.get("forum_terms", {}).get(lang, []))


HOME_SHARE = 0.25  # of the regional budget for the gun's home-country region (regions.toml home_share)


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


def plan(
    gun: str,
    origin: Origin | None,
    sites: SiteList,
    budget: int = config.MAX_QUERIES,
    regions: dict | None = None,
    learned: dict[str, list[str]] | None = None,
) -> list[Query]:
    """Build the query list for one run; never longer than `budget` (at least 1)."""
    regions = regions if regions is not None else load_regions()
    budget = max(1, budget)
    att = getattr(origin, "attachment", None) if origin else None  # an attachment search (D4): its own query words, no gun words
    if att and attachments.is_weak(gun, att) and attachments.anchor(att):
        gun = f"{gun} {attachments.anchor(att)}"  # "Kobra" alone finds 3D printers: "Kobra sight"
    queries: list[Query] = [Query(gun, kind="plain")]
    left = budget - 1
    detail_terms = attachments.query_terms(att) if att else config.DETAIL_TERMS

    ordered = sorted(sites.sites, key=lambda s: _PRIORITY_ORDER[s.priority])
    high = [s for s in ordered if s.priority == "high"]
    rest = [s for s in ordered if s.priority != "high"]

    n_high = min(len(high), left, max(1, int(left * HIGH_SITE_SHARE)) if high else 0)
    queries += [Query(gun, site=s.domain, kind="site") for s in high[:n_high]]
    left -= n_high

    if not att and is_ambiguous(gun) and budget >= 8:  # a short name collides with other things: also ask with a gun word (one slot, two with room)
        home_lang = (regions.get("regions", {}).get(home_region(origin, regions) or "", {}).get("langs") or [None])[0]
        words = ["firearm"] + ([HOME_GUN_WORD[home_lang]] if home_lang in HOME_GUN_WORD and budget >= 12 else [])
        queries += [Query(f"{gun} {w}", kind="variant") for w in words]
        left -= len(words)

    if budget >= 10 and not att:  # straight views for the Orthos section: English ones, then one in the language of a region (the gun's home first)
        views = view_queries(gun, origin, regions, budget)
        queries += views
        left -= len(views)
    old = is_old(origin)
    if old and left >= 4:  # era routing (G3): museums and archives with historical material come before the detail queries and are more of them
        hist = global_picks(gun, origin, regions.get("global_seeds", []), old, config.HISTORICAL_GLOBAL, historical=True, deep=budget >= DEEP_QUERIES)
        n_hist = min(len(hist), max(3, left // 2))  # at least 3, so the share is larger than the 2 museum seeds a normal run has even at 12 queries
        queries += [Query(gun, site=g["domain"], kind="seed") for g in hist[:n_hist]]
        left -= n_hist
    if not att and budget >= 8 and left >= 3:  # a gun board: also look for the attachments typical for this gun (PSO-1 on the SVD) for the Attachments section
        typ = [Query(f"{gun} {e['n'][0]}", kind="attachment") for e in attachments.typical(gun, 2 if budget >= 16 else 1)]
        queries += typ
        left -= len(typ)
    n_detail = min(len(detail_terms), left, max(1, round(budget * DETAIL_SHARE)) if left >= 3 else 0)
    queries += [Query(f"{gun} {t}", kind="detail") for t in detail_terms[:n_detail]]
    left -= n_detail
    already = {q.site for q in queries if q.kind == "seed"}
    verified_global = global_picks(gun, origin, regions.get("global_seeds", []), old, MAX_GLOBAL_SEEDS, skip=already, deep=budget >= DEEP_QUERIES)
    n_global = min(len(verified_global), left) if left >= 4 else 0  # museums: after the detail queries
    queries += [Query(gun, site=g["domain"], kind="seed") for g in verified_global[:n_global]]
    left -= n_global
    variants = [v for v in (origin.variants if origin else []) if v.casefold() != gun.casefold()][:2]
    n_var = min(len(variants), 0 if left < 5 else 1 if left < 8 else 2)  # other names of the same gun, when there is room
    queries += [Query(v, kind="variant") for v in variants[:n_var]]
    left -= n_var

    # regional slots: reserve the leftover user sites only when they would otherwise be starved
    shares = regions.get("routing", {}).get((origin.bloc if origin else "both"), None) \
        or regions.get("routing", {}).get("both", [])
    shares = [(r, s) for r, s in shares if r in regions.get("regions", {})]
    home = home_region(origin, regions)
    shares = with_home(shares, home, regions)
    cands = {
        r: region_candidates(r, r, regions["regions"][r], gun, origin, (learned or {}).get(r),
                             _forum_terms(regions, regions["regions"][r]), home=(r == home), old=old)
        for r, _ in shares
    }
    slots = allocate(left, shares)
    if home in slots and slots[home] < 2 <= left:  # the home region gets its seed AND its local-engine query
        donor = max((r for r in slots if r != home), key=lambda r: slots[r], default=None)
        if donor and slots[donor] > 1:
            slots[donor] -= 1
            slots[home] += 1
    chosen: dict[str, list[Query]] = {r: cands[r][: slots[r]] for r, _ in shares}
    for r, picked in chosen.items():  # G2: a region with VK words gives VK its share of the slots (at least one when it has four or more, so a small budget keeps its local query, seed and forum query), taken from the end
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

    for s in rest:  # whatever budget is left goes to the user's other sites
        if len(queries) >= budget:
            break
        queries.append(Query(gun, site=s.domain, kind="site"))
    return assign_engines(queries[:budget], origin.bloc if origin else "both")


YANDEX = "yandex images"
GOOGLE = "google images,startpage images"
# Engine rotation for the non-regional queries (None = all default engines, which also covers Bing, Brave ...).
# Yandex and Google/Startpage are used for EVERY gun; the bloc decides who gets the larger share.
ENGINE_ROTATION = {
    "eastern": (YANDEX, YANDEX, GOOGLE, None),
    "western": (GOOGLE, GOOGLE, YANDEX, None),
    "both": (YANDEX, GOOGLE, None),
    "ukrainian": (GOOGLE, YANDEX, GOOGLE, None),  # the Ukrainian web is mostly on Google; Yandex still has the Russian-language one
}


def assign_engines(queries: list[Query], bloc: str) -> list[Query]:
    """Give the plain-name queries (detail, site, global seed) an engine group in rotation. The first plain query
    and every regional query keep their own choice."""
    rotation = ENGINE_ROTATION.get(bloc, ENGINE_ROTATION["both"])
    out, n = [], 0
    for q in queries:
        if q.engines is None and not q.region and q.kind in ("site", "detail", "seed", "condition"):
            q = replace(q, engines=rotation[n % len(rotation)])
            n += 1
        out.append(q)
    return out


def summary(queries: list[Query]) -> dict[str, int]:
    """Queries per region ('' = global), for the run report."""
    out: dict[str, int] = {}
    for q in queries:
        out[q.region or "global"] = out.get(q.region or "global", 0) + 1
    return out
