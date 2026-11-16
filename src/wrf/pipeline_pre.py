"""Early steps of a run, moved out of pipeline.py (no change of behaviour): the origin of the typed name, the seed vetting, the sites read on their own
pages, saved pages and the Web Archive index, and the hard text / domain filters that run before anything is downloaded."""

from __future__ import annotations

import re

from wrf import (
    api_sources, archive_index, channels, blocklist, config, hijack_archive, listings, site_index, paths, direct, expand, fullsize, guard, museums, notices, precheck, regions, regions_direct, rivals, runctl, seedcheck, site_misses, trace,
)
from difflib import SequenceMatcher

from wrf import origin as origin_lookup
from wrf.origin import normalise
from wrf import saved_pages as saved_pages_mod
from wrf.gather import gather
from wrf.report import RunReport

from wrf import picture_checks  # noqa: E402
from wrf.picture_checks import BLOCK_STAGE  # noqa: E402,F401  (re-exported)


def close_names(typed: str, limit: int = 3) -> list[str]:
    """The table's names closest to what was typed (the same lines as the dropdown): for "Did you mean ...?"."""
    from wrf import suggest

    out: list[str] = []
    for s in suggest.suggestions(typed, limit * 2):
        # a clearly close name, not just any list entry
        near = SequenceMatcher(None, normalise(typed), normalise(s.run_as)).ratio() >= 0.7 or normalise(s.run_as).startswith(normalise(typed))
        if s.run_as and s.run_as.casefold() != typed.casefold() and s.run_as not in out and s.kind != "version" and near:
            out.append(s.run_as)
    return out[:limit]


_ICON_URL = picture_checks.ICON_URL


def resolve_origin(gun, typed, asked, provider, real_scorer, progress, report: RunReport):
    """(where, gun, regions_data): the origin of the name (a typo repaired, an unknown name checked by one search); sets the report's name fields."""
    where = origin_lookup.lookup(gun)  # offline: bundled table -> aliases -> Cyrillic -> both
    # a typo was repaired (kolibro -> kolibri): search for the repaired name, the folder keeps what was typed
    if where.corrected and not asked:
        report.corrected_name, gun = where.corrected, where.corrected
    # (0.28) an attachment of a known maker whose model the list does not have is an unknown name
    report.name_known = where.source in ("table", "alias", "attachment") and not (where.attachment or {}).get("unlisted")
    regions_data = origin_lookup.load_regions()
    kit = precheck.kit_words(gun)  # R37: "m1 abrams" holds a gun name (M1) but says tank: checked like an unknown name
    if (where.source == "default" or kit) and real_scorer and gun != "gun" and not asked and getattr(provider, "name", "") != "fixtures":
        progress("checking the name")  # a name the table does not know: one search says whether it is a gun at all, and where it is from
        pre = precheck.run(gun, provider)
        if pre.verdict == "not_gun":
            # not a gun (a vehicle, a missile, a banana): says why and what to do, with close names (0.28: item 21)
            raise precheck.NotAGun(typed, close_names(typed))
        if where.source != "default":
            return where, gun, regions_data
        # (D5) not in the tables and not a gun, but its pictures are sights / suppressors / lights: an unknown ATTACHMENT
        if pre.verdict == "attachment":
            entry = {"n": [gun], "type": pre.kind, "m": "", "c": [pre.country] if pre.country else [], "fits": [], "v": "from the pre-check: not in the attachments table"}
            where = origin_lookup.Origin(gun, origin_lookup.bloc_for_country(pre.country, regions_data) if pre.country else "both", pre.country, None, {}, "precheck", attachment=entry)
            report.origin_note = f"from a quick search of the name (it looks like a {pre.kind}" + (f", {pre.country})" if pre.country else ")")
        elif pre.country:
            where = origin_lookup.Origin(gun, origin_lookup.bloc_for_country(pre.country, regions_data), pre.country, None, {}, "precheck")
            report.origin_note = f"from a quick search of the name ({pre.country})"
    if not asked and gun != "gun" and (where.source in ("default", "precheck") or (where.attachment or {}).get("unlisted")):
        from wrf import suggest

        close = [s.run_as for s in suggest.suggestions(gun, 3) if s.run_as and s.run_as.casefold() != gun.casefold()]
        report.not_listed = "This name isn't in the app's list, so results may be less accurate." + (f" Did you mean: {', '.join(close)}?" if close else "")
    return where, gun, regions_data


def vet_seeds(gun, where, asked, provider, real_scorer, queries, regions_data, bl, report: RunReport, cache_dir, page_fetch, sites=None):
    """(queries, seed_pages, bl): the seeds read on their own pages, and the hijacked-domain check (once per release) over every seed / learned domain in use."""
    seed_pages = regions.direct_seeds(gun, where, regions_data, regions.is_old(where)) if (real_scorer and getattr(provider, "name", "") != "fixtures" and not asked and gun != "gun") else {}
    # R18b: sites with a search page of their own are read there, not by an engine "site:" query
    if seed_pages or (real_scorer and getattr(provider, "name", "") != "fixtures" and not asked and gun != "gun"):
        seed_pages = {**regions_direct.replacements([s.domain for s in (sites.sites if sites else [])], regions_data, where), **seed_pages}
    # the hijacked-domain check, once per release: no seed or learned domain that now serves spam is ever queried
    if real_scorer and getattr(provider, "name", "") != "fixtures":
        in_use = [q.site for q in queries if q.site and q.kind in ("seed", "learned")] + list(seed_pages)
        if in_use and page_fetch is not None:  # (a caller's own fetcher, the tests: checked at once, hijacked seeds are never queried)
            report.hijacked = seedcheck.vet(in_use, regions_data, (cache_dir or paths.cache_dir()) / "seed_check.json", fetch=page_fetch)
            if report.hijacked:
                bl = bl.with_hijacked(report.hijacked)
                queries = [q for q in queries if not (q.site and q.site in report.hijacked)]
                seed_pages = {d: t for d, t in seed_pages.items() if d not in report.hijacked}
        # (0.28) the check (its polite waits can take 20+ s) runs in the background: the search starts at once; finish_vet() joins it before
        # anything is downloaded
        elif in_use:
            import threading

            holder: dict = {}
            path = (cache_dir or paths.cache_dir()) / "seed_check.json"
            thread = threading.Thread(target=lambda: holder.setdefault("r", seedcheck.vet(in_use, regions_data, path, fetch=page_fetch)), daemon=True)
            thread.start()
            # a cached or quick answer is used at once (hijacked seeds are then never queried); a slow one (polite waits) finishes beside
            # the search
            thread.join(timeout=3)
            if holder.get("r") is not None:
                report.hijacked = holder["r"]
                if report.hijacked:
                    bl = bl.with_hijacked(report.hijacked)
                    queries = [q for q in queries if not (q.site and q.site in report.hijacked)]
                    seed_pages = {d: t for d, t in seed_pages.items() if d not in report.hijacked}
            else:
                report._vet = (thread, holder)
    return queries, seed_pages, bl


def finish_vet(report: RunReport, bl, seed_pages):
    """(bl, seed_pages) after the background hijack check has finished (immediately when none ran)."""
    pending = getattr(report, "_vet", None)
    if pending is None:
        return bl, seed_pages
    thread, holder = pending
    report._vet = None
    thread.join(timeout=120)
    try:
        report.hijacked = holder.get("r") or {}
    except Exception:
        report.hijacked = {}
    if report.hijacked:
        bl = bl.with_hijacked(report.hijacked)
        seed_pages = {d: t for d, t in seed_pages.items() if d not in report.hijacked}
    return bl, seed_pages


def search(provider, queries, eff, gun_keys, report: RunReport, misses, misses_path, *, gun: str = "", where=None, cache_dir=None):
    """Runs the planned queries (gather) and judges the results of the site: queries by name (R18c); the per-site counters are saved for the next run."""
    tr = trace.current()
    dropped_by_site: dict[str, int] = {}

    # a site: query result dropped when gathered: its page does not name the gun (the engines take the domain as a keyword)
    def site_drop(counter: str, why: str):
        def drop(cand, q) -> None:
            setattr(report, counter, getattr(report, counter) + 1)
            dropped_by_site[q.site] = dropped_by_site.get(q.site, 0) + 1
            tr.found([cand])
            tr.drop([cand], "site_query", f"result of the query on {q.site}: {why}")
        return drop

    from wrf import ambiguity

    suffix = None
    entry = ambiguity.collision_for(gun) if gun else None
    topic = (entry or {}).get("other") or (ambiguity.remembered(gun, cache_dir) if gun else "")
    if topic:  # on the collision list, or learned in an earlier run: ambiguous from the first query on
        report.ambiguous = topic
        # (a learned name is strict; a list entry only when it says so)
        report.ambiguous_strict = bool((entry or {}).get("strict")) or not entry
        suffix = ambiguity.suffixes(gun, where)
        report.ambiguous_suffix = suffix[0]
        tr.log(f"ambiguous name: also used for {topic}; the gun type '{suffix[0]}' is added to every query")

    def after_first(results):
        found = ambiguity.topic_of([c.title or "" for c in results], gun) if gun else ""
        if not found:
            return None
        report.ambiguous = found
        report.ambiguous_strict = True
        words = ambiguity.suffixes(gun, where)
        report.ambiguous_suffix = words[0]
        ambiguity.remember(gun, found, cache_dir)
        tr.log(f"ambiguous name (found by the titles of the first query): also used for '{found}'; the gun type '{words[0]}' is added to every other query")
        return words

    if gun_keys and hasattr(provider, "set_name_check"):  # (2026-11-16) no more result pages of a query once two in a row do not name the gun
        provider.set_name_check(lambda c: rivals.names_ours(rivals.candidate_text(c), gun_keys))
    per_query = gather(provider, queries, per_query_limit=eff.per_query, pages=eff.pages, names=gun_keys, suffix=suffix, after_first=None if suffix else after_first,
                       on_other_site=site_drop("site_other", "the page is on another site and its title does not name the gun"),
                       on_unnamed=site_drop("site_unnamed", "the page is on the site but its title does not name the gun"))
    for lst in per_query:
        channels.mark(lst)  # the Serbian gun channel DumDum: its thumbnails rank high (note T)
        # (0.24.1: the oEmbed answer names the channel; flag dumdum_oembed)
        channels.resolve(lst, gun_keys, misses_path.with_name("youtube_channels.json") if misses_path else None)
    if not runctl.current().stop_requested():  # (a stopped run saw only part of the queries: no news)
        site_misses.after_run(misses_path, misses, queries, per_query, dropped_by_site)
    return per_query


def own_pages(per_query, gun, where, provider, bl, report: RunReport, seed_pages, regions_data, page_fetch, progress) -> None:
    """Adds to `per_query`: the verified sites on their own search pages when every engine is blocked, and the museum / forum seed pages."""
    if hasattr(provider, "usable") and not provider.usable() and not runctl.current().cancelled:
        # every search engine is blocked this run: still search the verified sites on their own search pages
        report.engines_unavailable = True
        direct_cands, report.direct_sites = direct.run(
            gun, where, page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES), bl)
        if direct_cands:
            per_query.append(direct_cands)
    if real_scorer_index(provider):  # keyless museum / Commons APIs, each behind its own flag (api_sources.py)
        api_cands, report.api_sources = api_sources.run(gun, where)
        if api_cands:
            per_query.append(api_cands)
    # offline name indexes (C&Rsenal Arms Gallery, Prague Ranger gun pages): matched by name, no search page
    if real_scorer_index(provider):
        index_cands, report.index_sites = site_index.run(gun, where, page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES), bl)
        if index_cands:
            per_query.append(index_cands)
    if seed_pages:  # batch 4 picks (Europeana, Hermann Historica, Cody ...): the sites' own search pages, robots.txt and delays honoured
        progress("reading museum and forum search pages")
        seed_cands, report.direct_seeds = direct.run(gun, where, page_fetch or guard.PageFetcher(max_bytes=expand.PAGE_BYTES), bl, sites=seed_pages, limits=regions.direct_limits(regions_data))
        if seed_cands:
            per_query.append(seed_cands)


def real_scorer_index(provider) -> bool:
    return getattr(provider, "name", "") != "fixtures"


def saved_and_archived(per_query, gun, where, provider, saved_pages, report: RunReport) -> list:
    """Adds saved pages (--page, saved_pages/) and the Web Archive gallery index to `per_query`; returns the PDF addresses found there."""
    saved = saved_pages_mod.load(gun, where, explicit=saved_pages) if getattr(provider, "name", "") != "fixtures" or saved_pages else []
    if saved:
        per_query.append(saved_pages_mod.candidates(saved))
        report.saved_pages = len(saved)
    saved_pdfs = [u for p in saved for u in p.pdfs]
    archived, archived_pdfs = archive_index.gallery(gun, where) if getattr(provider, "name", "") != "fixtures" else ([], [])
    if archived:  # files of gated sites, listed by the Web Archive index shipped with the app
        per_query.append(archived)
        report.archive_gallery = len(archived)
        saved_pdfs += archived_pdfs
    copies = hijack_archive.gallery(gun, where) if getattr(provider, "name", "") != "fixtures" else []
    if copies:  # a hijacked domain as the Web Archive saved it before it turned into spam (H3)
        per_query.append(copies)
        report.hijack_copies = len(copies)
    return saved_pdfs


def ambiguity_gate(per_query, gun, where, report: RunReport):
    """(0.28.8) The ambiguous-name gate over every result list (the check itself: picture_checks.ambiguous_name)."""
    ctx = picture_checks.context_for("search", gun=gun, bl=None, report=report, where=where)
    return [picture_checks.CHECKS["ambiguous_name"](lst, ctx) for lst in per_query]


# the first five checks of picture_checks.SOURCES["search"]
HARD_FILTERS = ("bigger_version", "icons", "banned_words", "other_gun", "listing_page")


def hard_filters(per_query, gun, bl, report: RunReport):
    """Stock photo sites, watermark markers, airsoft / replica / toy / game words and titles that name another gun: dropped before any download (the checks: picture_checks.py)."""
    ctx = picture_checks.context_for("search", gun=gun, bl=bl, report=report)
    for name in HARD_FILTERS:
        per_query = [picture_checks.CHECKS[name](lst, ctx) for lst in per_query]
    return per_query
