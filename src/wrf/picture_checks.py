"""The text checks of a picture, in ONE place (cleanup step B5): every check is one function here, and the table SOURCES says which checks each
picture source runs, in which order.

A check takes a list of results (Candidate) and the run's Context and returns the ones it keeps. It reads only the result's own words (title, page and
picture address, domain, caption), never the picture: everything here runs before a download.

To ADD a check: write the function, give it a name in CHECKS, and put that name into the lists of SOURCES for every source that must run it. A source
that leaves a check out says so by not listing it: the list is the whole truth (tests/test_source_paths.py holds a copy of the table, so changing it is
always a deliberate change of one test).

Sources that do NOT run every check today (docs/CLEANUP_PLAN.md, C1 to C6: closing a gap changes which pictures are kept, so each is the user's decision):
page expansion writes no line into the debug table for what it drops here, and does not count its banned-words drops.
(Since C2 to C5, 2026-11-14, it runs every text check of the main search.)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from wrf import blocklist, fullsize, listings, museums, name_gate, rivals, trace
from wrf import origin as origin_lookup

BLOCK_STAGE = {blocklist.STOCK: "stock", blocklist.WATERMARK: "stock", blocklist.AIRSOFT_DOMAIN: "airsoft", blocklist.AIRSOFT_TEXT: "airsoft",
               blocklist.GAME_DOMAIN: "game", blocklist.GAME_TEXT: "game", blocklist.UNLAWFUL: "safety", blocklist.NOT_GUN: "gate", blocklist.HIJACKED: "safety", blocklist.BANNED: "game"}
# (2026-11-16) forum.guns.ru keeps every member photo under /forums/icons/forum_pictures/: that folder is not an icon folder (the 1P21 run lost all 27)
ICON_URL = re.compile(r"(?i)\.(?:svg|ico)(?:[?#]|$)|/(?:icons?|sprites?|share|social)[/_-](?!forum_pictures/)|(?:share|social|favicon|sprite)[-_.]")


class _Silent:
    """A debug table that takes no lines: for the sources that write none (page expansion, today)."""

    def __getattr__(self, name):
        return lambda *a, **k: None


@dataclass
class Context:
    """What the checks need to know about the run."""

    gun: str
    bl: blocklist.Blocklist | None
    report: object
    gun_keys: set | None = None  # the names that count as naming our gun (rivals.naming_keys / attachments.keys)
    where: object = None  # the gun's origin (maker, local names): the ambiguous-name gate
    att_board: object = None  # the typed name is an attachment
    real_scorer: bool = False  # the real CLIP scorer runs (not a test double): the source gate and the name gate are on
    gate: object = None  # the run's name gate (name_gate.for_gun), or None
    traced: bool = True  # False: the source writes no line into the debug table for what it drops here
    counted: bool = True  # False: the source does not count its banned-words drops in the run summary
    tr: object = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.tr is None:
            self.tr = trace.current() if self.traced else _Silent()


# ---- the checks ----------------------------------------------------------------------------------------------------------------------------------

def bigger_version(cands: list, ctx: Context) -> list:
    """Not a check: a result whose address has a known bigger version is rewritten to it first (museums, full-size rules), so the checks read the final address."""
    return fullsize.upgrade(museums.full_size(cands))


def icons(cands: list, ctx: Context) -> list:
    """(0.28.6) Vector images, icons and share buttons are never pictures of a gun."""
    kept = [c for c in cands if not ICON_URL.search(c.image_url or "")]
    if ctx.traced and len(kept) < len(cands):
        # the debug table says why (before, such a row ended as "not reached")
        ctx.tr.drop([c for c in cands if ICON_URL.search(c.image_url or "")], "cut", "the address is an icon, a share button or a vector image")
    return kept


def banned_words(cands: list, ctx: Context) -> list:
    """Stock photo sites, watermark markers, airsoft / replica / toy / game words and sites, unlawful trade, hijacked domains, the banned-words list (blocklist.check)."""
    report, tr = ctx.report, ctx.tr
    kept, counts = blocklist.filter_candidates(cands, ctx.bl, on_drop=(lambda c, why: tr.drop([c], BLOCK_STAGE.get(why, "airsoft"), why if why != blocklist.BANNED else f"banned word: {blocklist.banned_hit(blocklist.candidate_banned_text(c))}")) if ctx.traced else None)
    if ctx.counted:
        report.blocked_stock += counts.get(blocklist.STOCK, 0) + counts.get(blocklist.WATERMARK, 0)
        report.blocked_text += counts.get(blocklist.AIRSOFT_DOMAIN, 0) + counts.get(blocklist.AIRSOFT_TEXT, 0)
        report.blocked_games += counts.get(blocklist.GAME_DOMAIN, 0) + counts.get(blocklist.GAME_TEXT, 0)
        report.blocked_text += counts.get(blocklist.UNLAWFUL, 0) + counts.get(blocklist.HIJACKED, 0)  # counted with the other text blocks
        # (banned words: anime, fan art, AI art ... counted with the game / render drops)
        report.blocked_games += counts.get(blocklist.BANNED, 0)
        report.not_gun += counts.get(blocklist.NOT_GUN, 0)
    return kept


def other_gun(cands: list, ctx: Context) -> list:
    """The title / page address / file name / caption names a DIFFERENT gun and not ours (rivals.drop_other_gun; an attachment board has its own sibling rules there)."""
    tr = ctx.tr
    kept, other = rivals.drop_other_gun(cands, ctx.gun, on_drop=(lambda c, o: tr.drop([c], "name_rival", f"title / address names another gun: {o}")) if ctx.traced else None)
    ctx.report.other_gun += other
    return kept


def listing_page(cands: list, ctx: Context) -> list:
    """A category / listing / search page or a pin whose title names no gun of ours (listings.drop_listing_pages)."""
    tr = ctx.tr
    kept, listed = listings.drop_listing_pages(cands, ctx.gun, on_drop=(lambda c, why: tr.drop([c], "name_rival", why)) if ctx.traced else None)
    ctx.report.listing_pages += listed
    return kept


def ambiguous_name(cands: list, ctx: Context) -> list:
    """(0.28.8) An ambiguous name: every title / address must hold a weapon word, a maker word or the gun's local name; the words of the collision (cable, SSD ...) drop a title outright."""
    report = ctx.report
    if not report.ambiguous:
        return cands
    from wrf import ambiguity
    from wrf.origin import has_cyrillic

    where = ctx.where
    entry = ambiguity.collision_for(ctx.gun)
    maker = {w for w in origin_lookup.normalise(getattr(where, "manufacturer", "") or "").split() if len(w) > 2}
    local = {v for v in (getattr(where, "labels", None) or {}).values() if v and has_cyrillic(v)} | {n for n in (getattr(where, "names", None) or []) if has_cyrillic(n)}
    kept = []
    for c in cands:
        text = rivals.candidate_text(c)
        hit = ambiguity.collision_hit(text, entry) if entry else None
        if hit or (report.ambiguous_strict and not ambiguity.title_ok(text + " " + (c.domain or ""), maker, local)):
            report.other_gun += 1
            report.ambiguity_dropped += 1
            ctx.tr.drop([c], "name_rival", f"ambiguous name ({report.ambiguous}): " + (f"the word '{hit}'" if hit else "the title has no weapon word, maker or local name"))
        else:
            kept.append(c)
    return kept


def source_gate(cands: list, ctx: Context) -> list:
    """(0.28.6) Pictures from the Commons API must name our gun in their title / file name (a "CZ Standard division handgun" names no 75); a repost page (mavink, wiki2) that names
    ANOTHER model needs the picture's own address to name ours. Everything else is as before."""
    gun, gun_keys = ctx.gun, ctx.gun_keys
    if not (gun_keys and ctx.real_scorer) or ctx.att_board or gun == "gun":
        return cands
    kept = []
    for c in cands:
        text = rivals.candidate_text(c) + " " + (getattr(c, "alt", "") or "")
        why = None
        if c.source == "commons-api" and not rivals.names_ours(text, gun_keys):
            why = "a Commons picture whose title and file name do not name the gun"
        elif rivals.is_aggregator(c) and rivals.names_other_gun(f"{c.title or ''} {c.page_url or ''}", gun) and not rivals.names_ours(text, gun_keys):
            why = "a repost page that names another model, and the picture's own address does not name ours"
        if why is None:
            kept.append(c)
        else:
            ctx.report.other_gun += 1
            ctx.tr.drop([c], "name_rival", why)
    return kept


def name_gate_check(cands: list, ctx: Context) -> list:
    """(0.28) Unknown / ordinary-word / short-numbered names: the title or address must hold the name (name_gate.py). The run adds up the drops in report.name_gated."""
    tr = ctx.tr
    out, dropped = name_gate.apply([cands], ctx.gate, on_drop=(lambda c, mode: tr.drop([c], "name_rival", f"title / address does not hold the name ({mode} name rule)")) if ctx.traced else None)
    ctx.report.name_gated = (getattr(ctx.report, "name_gated", 0) or 0) + dropped
    return out[0]


CHECKS = {"bigger_version": bigger_version, "icons": icons, "banned_words": banned_words, "other_gun": other_gun, "listing_page": listing_page,
          "ambiguous_name": ambiguous_name, "source_gate": source_gate, "name_gate": name_gate_check}

# Which checks each picture source runs, in this order. THE table: a check that is not listed for a source does not run there.
SOURCES = {
    # the results of every search query, and of everything that joins them before the checks: the sites' own search pages, museum pages, the
    # keyless
    # APIs, the site indexes, saved pages and the archive galleries
    "search": ("bigger_version", "icons", "banned_words", "other_gun", "listing_page", "ambiguous_name", "source_gate", "name_gate"),
    # the pictures found on expanded pages, in two steps: before the per-site cap and the "rejected in an earlier run" list ...
    # (C2, approved 2026-11-14) the icon / share-button / vector address filter here too
    "expansion_found": ("bigger_version", "icons", "banned_words"),
    # ... and after them, before the download
    # (C3 to C5, 2026-11-14) with the three name checks of the main search: the ambiguous-name gate, the Commons / repost-page gate and the name gate
    "expansion_download": ("other_gun", "listing_page", "ambiguous_name", "source_gate", "name_gate"),
    # full-size originals found for thumbnails: they keep the title and page of a result that already passed "search"
    "originals": ("banned_words",),
}
QUIET = ("expansion_found", "expansion_download", "originals")  # sources that write no debug-table line here ...
UNCOUNTED = ("expansion_found", "originals")  # ... and whose banned-words drops are not in the run summary


def context_for(source: str, **values) -> Context:
    """The Context of a source: `traced` / `counted` as the table above says."""
    return Context(traced=source not in QUIET, counted=source not in UNCOUNTED, **values)


def run(source: str, cands: list, ctx: Context) -> list:
    """One list of results through the checks of `source`."""
    for name in SOURCES[source]:
        cands = CHECKS[name](cands, ctx)
    return cands


def run_lists(source: str, per_query: list[list], ctx: Context) -> list[list]:
    """The result lists of every query through the checks of `source`: check by check, every list in turn."""
    ctx.report.name_gated = 0 if "name_gate" in SOURCES[source] else getattr(ctx.report, "name_gated", 0)
    for name in SOURCES[source]:
        per_query = [CHECKS[name](lst, ctx) for lst in per_query]
    return per_query


def reference_reject(gun: str, bl, gun_keys):
    """The rule of the reference match (0.26, A6): a picture that only LOOKS like the named ones is never added when its own words fail these checks. Not the same list as
    "search": the other-gun check reads the title / address and the file name (not the caption, not the two-guns rule), and the page rule is listings.unspecific_page plus
    'a Pinterest page that does not name ours'. Returns a function of an ImageRecord: True = do not add."""
    return lambda r: bool(rivals.names_other_gun(rivals.candidate_text(r.candidate), gun) or rivals.names_other_gun(rivals.file_text(r.candidate), gun, glued=True)
                          or blocklist.check(r.candidate, bl)
                          or (gun_keys and (listings.unspecific_page(r.candidate, gun_keys) or (any(h in (r.candidate.domain or "") for h in listings._GENERIC_PAGE_HOSTS) and not rivals.names_ours(rivals.candidate_text(r.candidate), gun_keys)))))
