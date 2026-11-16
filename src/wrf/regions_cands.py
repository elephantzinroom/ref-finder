"""The regional query candidates of one region (regions.py re-exports them)."""

from __future__ import annotations

import re

from wrf import search_name
from wrf.origin import Origin, has_cyrillic, normalise, sr_latin
from wrf.regions_base import Query
from wrf import words

_WORDS = words.load("regions_cands")  # this module's word lists: data/words_regions_cands.toml

_CYR_NUMBER = re.compile(r"([А-Яа-яЁё]{2,})(\d)")


_STRIP = re.compile(r"(?i)strip|разбор|rozeb|zerleg|demont|démont|desmont|smontaggio|rozbi")


def hyphenated(text: str) -> str | None:
    """'АК74' -> 'АК-74' (a Cyrillic model name written without its hyphen); None when there is nothing to change."""
    if not has_cyrillic(text):
        return None
    out = _CYR_NUMBER.sub(lambda m: m.group(1) + "-" + m.group(2), text)
    return out if out != text else None


_CYR_TYPE = dict(_WORDS["cyr_type"])


def short_code_with_type(label: str, gun: str) -> str:
    """A Cyrillic label that is only a short code (ТТ, ПМ, АПС, СВД, ПК, РПК: up to 4 letters, no digit) gets the word for the kind of gun in front of it, in ONE place for every
    eastern gun; any other label is returned as it is."""
    bare = label.replace(" ", "")
    if not (0 < len(bare) <= 4 and bare.isalpha() and has_cyrillic(bare)):
        return label
    from wrf import rivals

    return f"{_CYR_TYPE.get(rivals.gun_type(gun) or '', 'оружие')} {label}"


def local_name(gun: str, region: dict, origin: Origin | None) -> str:
    """The gun's name in the region's first language that the table has a name for (else `gun`)."""
    if origin is None:
        return gun
    label = next((origin.labels[lang] for lang in region.get("langs", []) if lang in origin.labels), gun)
    words = label.split()
    label = short_code_with_type(label, gun)  # (0.28) a bare code (ТТ, ПМ, АПС, ПК) finds nothing: "пистолет ТТ"
    # 0.24.2: "Strzelba KS-23" - the type word finds every shotgun, the code is the name
    if 1 < len(words) <= 3 and normalise(words[0], False) in search_name.TYPE_WORDS and any(c.isdigit() for c in " ".join(words[1:])) and len(" ".join(words[1:])) <= 12:
        label = " ".join(words[1:])
    if label != gun and normalise(label, False) == normalise(gun, False):
        return gun  # (0.21.2, note H) "ČZ 75" in a German search: the same name with a caron is not a local name, the usual spelling is
    if set(normalise(label, False).split()) < set(normalise(gun, False).split()):
        return gun  # the local name is only a part of the search name ("SPAS-12" for "Franchi SPAS-12"): the bare model finds other things
    label_words, gun_words = normalise(label, False).split(), normalise(gun, False).split()
    latin = [w for w in label_words if w.isascii()]
    if (latin and latin != label_words and set(latin) <= set(gun_words) and len(latin) <= 2 and any(w.isalpha() for w in latin)
            # a local label that is a short code with a local word ("K2 소총"): the maker in front, as in the search name
            and any(w.isalpha() and not w.isascii() and not has_cyrillic(w) for w in label_words)):
        lead = [w for w in gun.split() if normalise(w, False) and not set(normalise(w, False).split()) <= set(label_words)]
        if lead and gun.split()[0] == lead[0]:
            return " ".join(lead[:1]) + " " + label
    return label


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
    skip: frozenset[str] | set[str] = frozenset(),
    more_seeds: tuple[list[str], list[str]] | None = None,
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
    from wrf import launchers

    if launchers.find(gun, list(getattr(origin, "names", None) or [])) is not None:  # a launcher is not field-stripped (0.24.1, note W.4)
        terms = [t for t in terms if not _STRIP.search(t)]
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
    # (skip: read on their own search page, or muted: regions_direct / site_misses)
    region_seeds = [s for s in region.get("seeds", []) if s.get("verified") and s["domain"] not in skip]
    # (2026-11-16) the source sites that fit this gun (source_sites.toml): its model forum / maker site right after the region's first seed (a
    # measured site keeps its query: in the replays the Colt Python lost Rock Island and the AK-74 osob.store), the region's sites after the seeds
    first, more = more_seeds or ([], [])
    known = {s["domain"] for s in region_seeds}
    region_seeds = region_seeds[:1] + [{"domain": d} for d in first if d not in known] + region_seeds[1:] + [{"domain": d} for d in more if d not in known]
    if old:  # era routing (G3): this region's historical sources first
        region_seeds.sort(key=lambda s: 0 if s.get("historical") else 1)
    seeds = [Query(text, site=s["domain"], language=lang, region=region_name, kind="seed") for s in region_seeds]
    seed_domains = {s.site for s in seeds}
    picked = [
        Query(text, site=d, language=lang, region=region_name, kind="learned")
        for d in (learned or [])
        if d not in seed_domains and d not in skip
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
    # G2: the VK queries ("<name> фото vk.com") come last in the candidates; plan() gives them their share of the region's slots
    if vk_terms:
        order += [Query(f"{text} {t}", site="vk.com", engines=engines[0].get("engines") if engines else None, language=lang, region=region_name, kind="vk") for t in vk_terms]
    return order
