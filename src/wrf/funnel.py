"""The run funnel: how many images were left after each step, and what removed the rest.

Built from the counters in a RunReport so every filter shows up (also with 0), which makes it
obvious where a board lost its images.
"""

from __future__ import annotations

import html

from wrf import paths

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    label: str
    left: int  # images still in play after this step
    dropped: int = 0  # removed by this step (negative = images added by it)


def _n(report, name: str) -> int:
    return int(getattr(report, name, 0) or 0)


def build(report) -> list[Step]:
    """Ordered steps from 'found' to 'on the board'. `report` is a pipeline.RunReport."""
    steps = [Step("found by the searches", _n(report, "found"))]
    left = steps[0].left

    def drop(label: str, count: int, only_if_any: bool = False) -> None:
        nonlocal left
        if only_if_any and not count:  # (0.28) a line that only a stopped run can have is not shown at 0
            return
        left -= count
        steps.append(Step(label, left, count))

    dropped = getattr(report, "dropped", {}) or {}
    drop("site query: other site, gun not named", _n(report, "site_other"))
    drop("site query: on the site, gun not named", _n(report, "site_unnamed"))
    drop("stock photo sites / watermark URLs", _n(report, "blocked_stock"))
    drop("airsoft / replica words (title, URL, domain)", _n(report, "blocked_text"))
    drop("video game / 3D render sites and words", _n(report, "blocked_games"))
    drop("electronics, appliance, toy and model-kit words", _n(report, "not_gun"))
    drop("names a different gun (title / address)", _n(report, "other_gun"))
    drop("category / listing page (no gun in the title)", _n(report, "listing_pages"))
    drop("title / address cannot be about this name (unknown, ordinary-word or short model name)", _n(report, "name_gated"))
    drop("search result says it is too small", _n(report, "skipped_small"))
    sent = getattr(report, "candidates", None)  # a report without it has no --max cut to show
    capped = _n(report, "host_capped")
    drop("cut by the --max limit", max(0, left - sent - capped) if sent is not None else 0)
    drop("too many from one image site (per-site cap)", capped)
    drop("download failed", _n(report, "download_failed"))
    drop("not fetched (the run was stopped)", _n(report, "not_fetched"), only_if_any=True)
    drop("added: Yandex copies of unreachable images", -_n(report, "yandex_copies"))
    drop("added: Web Archive copies of dead image links", -_n(report, "wayback"))
    drop("too small after download", int(dropped.get("small", 0)))
    drop("blurry", int(dropped.get("blurry", 0)))
    drop("fake transparency (checkerboard background)", int(dropped.get("checkerboard", 0)))
    drop("broken or missing file", int(dropped.get("broken", 0)) + int(dropped.get("missing", 0)))
    drop("added: full-size originals from source pages", -_n(report, "upgraded"))
    drop("added: other images from expanded pages", -_n(report, "expanded_added"))
    drop("added: drawing pages from PDF documents", -_n(report, "diagram_pages"))
    drop("duplicates", _n(report, "duplicates"))
    drop("graphic content", _n(report, "unsafe"))
    drop("not about firearms (electronics, appliances, clothing, medals ...)", _n(report, "unrelated"))
    drop("game title or studio read in the picture", _n(report, "game_ocr"))
    drop("game inventory / stats screen read in the picture", _n(report, "game_ui"))
    drop("clearly another type of gun (pistol / rifle / SMG / shotgun)", _n(report, "other_type"))
    drop("general militaria (medals, swords, grenades, uniforms ...)", _n(report, "militaria"))
    drop("accessories (pouches, holsters, bayonets, slings, cases ...)", _n(report, "accessories_dropped"))
    drop("collage / infographic / text-heavy", _n(report, "collages"))
    drop("video game or 3D render look (image)", _n(report, "game_image"))
    drop("airsoft or toy look (image)", _n(report, "fake_image"))
    drop("person is the subject, no gun visible", _n(report, "people_dropped"))
    drop("suggestive picture (always dropped)", _n(report, "suggestive_dropped"))
    drop("illustration / anime / AI-art look (not a technical drawing)", _n(report, "illustration_dropped"))
    drop("manual page that is only text (not a drawing)", _n(report, "text_pages_dropped"), only_if_any=True)
    drop("looks like a rival gun of another type (CLIP)", _n(report, "rival_lost"))
    drop("text does not name the gun and unlike the pictures that do", _n(report, "cluster_lost"))
    drop("not the right gun", _n(report, "wrong_gun"))
    cut = _n(report, "board_cut")
    drop("over the board size (saved in the extra folder)", cut)
    placed = getattr(report, "placed", None)
    if isinstance(placed, int) and left > placed:  # (0.28: also when NOTHING was placed: the funnel must always end with what the board really holds)  # 0.24.1 (note W.2): the arithmetic above said 78, the board had 9 - what the later steps left out gets its own line, and the last line is what is really placed
        drop("not placed on the board (its text does not name the gun, or no section took it)", left - placed)
    elif isinstance(placed, int) and placed > left:  # (the other way round: pictures added after the steps above - page expansion, full-size originals)
        drop("added: pictures found later (page expansion, full-size originals)", left - placed)
    steps.append(Step("on the board", left))
    return steps


def expansion_line(report) -> str:
    """"Expanded N pages, +M kept" (empty when no page was expanded)."""
    pages = _n(report, "expanded_pages")
    if not pages:
        return ""
    added, kept = _n(report, "expanded_added"), _n(report, "expanded_kept")  # (0.28) both numbers: what passed the checks, and what of it is on the board or in the extra folder
    return f"Expanded {pages} pages: +{added} pictures passed the checks, {kept} of them are on the board or in the extra folder."


def native_line(report) -> str:
    """'Native share: 18 of 421 pictures (4 %) come from sites of the gun's home country (JP).' (0.23, note Q); empty when the gun's country is unknown."""
    n, total, country = getattr(report, "native_share", (0, 0, "")) or (0, 0, "")
    if not country or not total:
        return ""
    return f"Native share: {n} of {total} pictures ({100 * n / total:.0f} %) come from sites of the gun's home country ({country})."


def yield_line(report) -> str:
    """'Query learning: left out ...; strong ...' (0.22, note J): which kinds of query the program learned to skip or to value on this PC."""
    note = getattr(report, "yield_notes", None) or {}
    parts = []
    if note.get("left_out"):
        parts.append("left out because they brought almost nothing in earlier runs (asked again every 4th run): " + ", ".join(note["left_out"]))
    if note.get("strong"):
        parts.append("strong: " + ", ".join(note["strong"]))
    return "Query learning: " + "; ".join(parts) + "." if parts else ""


def engine_line(report) -> str:
    """'Search engines: yandex ok (...); bing skipped for this run: ...' for the built-in search, empty otherwise."""
    health = getattr(report, "engine_health", None) or {}
    if not health:
        return ""
    line = "Search engines: " + "; ".join(f"{name} {status}" for name, status in health.items()) + "."
    if getattr(report, "stopped_early", "") == "stopped by the user" or getattr(report, "offline", False):  # (0.28) a stopped run says only that it was stopped: no engine is blamed
        return ""
    if getattr(report, "engines_unavailable", False):
        sites = ", ".join(getattr(report, "direct_sites", []) or []) or "none gave results"
        line = ("SEARCH ENGINES WERE UNAVAILABLE THIS RUN (all blocked), so only the Web Archive index and these sites' own "
                f"search pages were used: {sites}. " + line)
    return line


def originals_line(report) -> str:
    """"Full-size originals: 12 of 60 (20%)" - board images taken from a full-size rule or a source page."""
    placed = _n(report, "placed")
    if not placed:
        return ""
    n = _n(report, "board_originals")
    return f"Full-size originals: {n} of {placed} ({round(100 * n / placed)}%)."


RED, GREEN = "#e5534b", "#3fb950"  # minus / plus counts (Z): readable on a light and on a dark window
ANSI_RED, ANSI_GREEN, ANSI_OFF = "\033[31m", "\033[32m", "\033[0m"


def _cells(steps: list[Step]) -> list[tuple[str, int, str, int]]:
    """(label, left, tail text, sign) per step: sign -1 = images removed, +1 = images added, 0 = nothing."""
    out = []
    for s in steps:
        if s.dropped > 0:
            out.append((s.label, s.left, f"-{s.dropped}", -1))
        elif s.dropped < 0:
            out.append((s.label, s.left, f"+{-s.dropped}", 1))
        else:
            out.append((s.label, s.left, "0" if s.label not in ("found by the searches", "on the board") else "", 0))
    return out


def format_lines(steps: list[Step], colour: str = "") -> list[str]:
    """The table, one line per step, numbers right-aligned in columns. Plain text by default (the run summary file stays plain);
    colour="html" or "ansi" paints the minus counts red and the plus counts green (the Details box, a console)."""
    width = max(len(s.label) for s in steps)
    lines = []
    for label, left, tail, sign in _cells(steps):
        cell = f"{tail:>6}"
        if colour == "html" and sign:
            cell = f'<span style="color:{RED if sign < 0 else GREEN}">{cell}</span>'
        elif colour == "ansi" and sign:
            cell = f"{ANSI_RED if sign < 0 else ANSI_GREEN}{cell}{ANSI_OFF}"
        text = f"{label:<{width}}  {left:5d}  "
        lines.append((html.escape(text) if colour == "html" else text) + cell)
    return lines


def details_html(head: list[str], steps: list[Step], tail: list[str]) -> str:
    """The Details box (R11): head lines, then a bordered table Step | Change | Left (minus counts red, plus counts green, last row "On the board"), then the tail lines."""
    border = "border:1px solid #888888"
    cell = f"{border}; padding:2px 8px"
    rows = [f'<tr><th align="left" style="{cell}">Step</th><th align="right" style="{cell}">Change</th><th align="right" style="{cell}">Left</th></tr>']
    for label, left, change, sign in _cells(steps):
        colour = f' color="{RED if sign < 0 else GREEN}"' if sign else ""
        shown = html.escape(label[:1].upper() + label[1:])
        bold = ("<b>", "</b>") if label == "on the board" else ("", "")
        rows.append(f'<tr><td style="{cell}">{bold[0]}{shown}{bold[1]}</td><td align="right" style="{cell}"><font{colour}>{change}</font></td>'
                    f'<td align="right" style="{cell}">{bold[0]}{left}{bold[1]}</td></tr>')
    table = f'<table cellspacing="0" cellpadding="0" style="border-collapse:collapse; {border}">' + "".join(rows) + "</table>"
    text = lambda lines: "".join(f"<p style='margin:0'>{html.escape(x) or '&nbsp;'}</p>" for x in lines)  # noqa: E731
    return text(head) + table + text(tail)


def explain(steps: list[Step]) -> str:
    """One sentence naming the biggest losses."""
    losses = sorted((s for s in steps if s.dropped > 0), key=lambda s: -s.dropped)[:3]
    if not losses:
        return "Nothing was removed."
    parts = [f"{s.label} ({s.dropped})" for s in losses]
    return "Biggest losses: " + "; ".join(parts) + "."


def origin_line(report) -> str:
    """'Origin: eastern (from maker Canik (TR))' for the run summary; empty for the usual table / alias origins."""
    note = getattr(report, "origin_note", "")
    return f"Origin: {report.bloc} ({note})." if note else ""


def archive_line(report) -> str:
    """(0.26.1, add-on AA) 'Archive documents: 2 offered (archive.org/x: rights not stated), 1 Wayback copy.' for the run summary and Details; "" when the add-on found nothing."""
    docs = getattr(report, "archive_docs", None) or []
    way = getattr(report, "archive_wayback", 0)
    if not docs and not way:
        return ""
    rights = "; ".join(f"{title} [{rights}]" for title, _, rights in docs[:6])
    return f"Archive documents: {len(docs)} offered ({rights})" + (f", {way} Wayback copies of dead addresses" if way else "") + "."


def ambiguity_note(report) -> str:
    """(0.28.8) The plain-words note when the name is also used for other things, or when the weapon-look gate dropped a large share / left a small board."""
    gated = getattr(report, "ambiguity_dropped", 0) or 0  # dropped by the ambiguous-name title rule
    seen = (getattr(report, "look_seen", 0) or 0) + gated
    dropped = (getattr(report, "look_dropped", 0) or 0) + gated
    placed = getattr(report, "placed", 0) or 0
    asked = getattr(report, "board_size", None) or 60
    # only when the gates dropped a large share of the pictures AND the board ended small (a full board needs no warning, whatever the name)
    if not (seen >= 8 and dropped >= 0.3 * seen and placed < 0.5 * asked):
        return ""
    kind = getattr(report, "ambiguous_suffix", "") or "firearm"
    return f"This name is also used for other things. Try adding the gun type, e.g. '{getattr(report, 'gun', '') or 'name'} {kind}'."


def variant_line(report) -> str:
    """(0.28.7) "Pictures naming CZ 75 Compact: 31 passed every check, 24 on the board": tells a supply limit from a ranking fault."""
    total, on = getattr(report, "variant_named", (0, 0)) or (0, 0)
    return f"Pictures naming the typed version: {total} passed every check, {on} on the board." if total else ""


def manuals_line(report) -> str:
    """'Manuals: 2 saved (Diagrams & manuals), 2 drawing pages on the board, 1 left out (text names neither the gun nor firearms), 31 pages skipped.' for the run summary."""
    manuals = getattr(report, "manuals", None) or []
    if not manuals:
        return ""
    saved = sum(1 for m in manuals if m.saved_name)
    off_topic = sum(1 for m in manuals if not getattr(m, "relevant", True))
    skipped = sum(m.pages_skipped for m in manuals)
    saved = getattr(report, "manuals_saved", 0) or saved
    skipped_docs = len(manuals) - saved
    tail = f" ({skipped_docs} skipped: no drawings, not about this gun, or a duplicate)" if skipped_docs > 0 else ""
    how = "linked, not saved" if getattr(report, "pdf_link_only", False) else "saved"  # (0.28.8) "PDF link only": no PDF is copied next to the board, so the line must not say "saved"
    return f"Manuals: {saved} {how}{tail}; one drawing page each on the board; {skipped} pages skipped (covers, text, blank, further pages)."


def stopped_line(report) -> str:
    """First note of the summary when the run ended early, and the sites that were skipped."""
    lines = []
    if getattr(report, "stopped_early", ""):
        lines.append("Stopped by you: the board was written from what had been found so far." if report.stopped_early == "stopped by the user" else f"Stopped early ({report.stopped_early}): the board was written from what had been found so far.")
        slow = getattr(report, "slow_sites", None) or []
        if slow and "time" in report.stopped_early:
            lines.append("Sites that slowed the run: " + ", ".join(f"{h} ({s} s of waiting)" for h, s in slow) + ".")
    skipped = getattr(report, "skipped_sites", None) or {}
    if skipped:
        lines.append("Sites limited or skipped in this run: " + ", ".join(f"{h} ({why})" for h, why in sorted(skipped.items())) + ".")
    return "\n".join(lines)


def timing_line(report) -> str:
    """'Time: search 41 s, download 120 s ... (total 341 s)' for the run summary."""
    t = getattr(report, "timings", None) or {}
    if not t:
        return ""
    line = "Time: " + ", ".join(f"{k} {v:.0f} s" for k, v in t.items() if v >= 0.5) + f" (total {sum(t.values()):.0f} s)."
    more = getattr(report, "timing_detail", None) or {}
    if more:
        line += " Inside: " + ", ".join(f"{k} {v:.0f} s" for k, v in more.items() if v >= 0.5) + "."
    slow = [(h, s) for h, s in (getattr(report, "slow_sites", None) or []) if s >= 30]
    if slow:  # (0.21.2) where the polite waiting went: the sites with a long Crawl-delay
        line += " Waiting per site: " + ", ".join(f"{h} {s} s" for h, s in slow) + "."
    return line


def condition_line(report) -> str:
    """'Condition search: oil. Wear section: oil 9, rust 2 ...' (empty for a normal run)."""
    asked = getattr(report, "conditions", ()) or ()
    if not asked:
        return ""
    from wrf import condition

    counts = getattr(report, "wear_labels", {}) or {}
    shown = ", ".join(f"{condition.label(k)} {n}" for k, n in counts.items())
    return f"Condition search: {', '.join(condition.label(c) for c in asked)}. Wear section: {shown or 'nothing found'}."


def cache_line(report) -> str:
    """'Cache: 41 MB (this run deleted 120 unused pictures, 310 MB) ...' for Details, the summary file and the command line."""
    done = getattr(report, "cache_cleanup", None) or {}
    freed = f"; this run deleted {done.get('removed', 0)} unused pictures ({paths.size_text(done.get('freed_bytes', 0) / (1024 * 1024))})" if done else ""
    known = _n(report, "skipped_known") + _n(report, "skipped_known_expand")
    skipped = f"; {known} pictures rejected in an earlier run were not downloaded again" if known else ""
    return f"Cache: {paths.size_text(getattr(report, 'cache_mb', 0.0))}{freed}{skipped}. Pictures that are not on the board are deleted at the end of every run; copies of used pictures after 7 days without use."
