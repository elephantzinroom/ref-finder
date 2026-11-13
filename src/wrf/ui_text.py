"""Plain-text helpers of the window (no Qt needed): progress message -> percent, the one-sentence run summary, filter checkbox texts.
Re-exported by ui.py."""

from __future__ import annotations

from wrf import connectivity, filters, funnel, notices, wikimedia
from wrf.report import RunReport

# Progress messages from pipeline.run -> percent complete (prefix match, in run order).
_STAGES = (
    ("searching", 5),
    ("downloading", 20),
    ("checking", 55),
    ("looking", 60),
    ("removing", 65),
    ("classifying", 70),
    ("sorting", 90),
    ("writing", 95),
)

# one checkbox per switchable filter; checked = the filter is ON (default)
FILTER_TEXT = {
    "graphic": "Filter sensitive content (recommended)",
    "stock": "Hide stock photo sites",
    "blurry": "Hide blurry images",
    "small": "Hide small pictures and action shots",
    "accessories": "Hide accessories",
    "attachments": "Include attachments",
    "clean": "Re-save pictures as clean copies (recommended)",
}
# the line under each checkbox (muted); the graphic one is the plain description of what the filter does
FILTER_HELP = {
    "graphic": "Hides images that may contain graphic material.",
    "stock": "Leaves out stock photo sites and watermarked previews.",
    "blurry": "Unticked: blurry pictures are kept and ranked last.",
    "small": "Keeps only pictures of at least 1200 px. Unticked: sharp pictures down to 800 px are allowed, ranked below the full-size ones.",
    "accessories": "Pouches, holsters, bayonets, slings, cases and cleaning kits. Unticked: kept in a last section.",
    "clean": "Safety feature: each downloaded picture is opened in a separate process and saved again, so hidden data in the original file is removed. Camera and location data are removed too.",
    "attachments": "Also looks for the optics, suppressors and lights typical for the gun and shows up to 10 of them in their own section.",
}

PDF_TEXT = ("Save PDFs and link them", "Link only, don't save")  # the "PDF manuals" dropdown (R27), in settings order (save, link)
PDF_TIP = "PDFs from unknown sites can be unsafe: open saved ones at your own risk. Link only keeps the links in the documents page and saves no PDF; the board's drawing pages are always clean pictures made by the app."
def manuals_question(count: int, linked_in: str = "") -> tuple[str, str]:
    """(window title, question) asked after a run that found manuals. `linked_in`: the file name of the run's documents page when "PDF link only" is on (0.28.8):
    no PDF was saved then, so the question says where the links are instead of "were saved"."""
    if linked_in:
        return "Manuals linked", f"{count} manuals and documents were found. Their links are listed in {linked_in} next to the board. Open the list?"
    return "Manuals saved", f"{count} manuals and documents were saved next to the board. Open the list?"


PATENT_TEXT = ("Photos + patents", "Photos only", "Patents only")  # the search mode dropdown (R21), in settings.PATENT_MODES order
PATENT_TIP = "Photos + patents: web photos and, when the app has them, patent drawings. Patents only: no web search, just the drawings of the gun's patents from the app's list."


def stage_percent(message: str) -> int | None:
    """Map a pipeline progress message to 0-100, or None if it is not a known stage."""
    for prefix, percent in _STAGES:
        if message.startswith(prefix):
            return percent
    return None

def summary(report: RunReport) -> str:
    """One plain sentence about what the run produced."""
    if getattr(report, "offline", False):
        return connectivity.lost_text(getattr(report, "offline_percent", None)) + (f" {report.placed} images were sorted for {report.gun} from what was found before." if report.placed else "")
    if report.placed == 0:
        if report.stopped_early:
            return (f"Stopped by you before any usable image was found for {report.gun}." if report.stopped_early == "stopped by the user" else f"Stopped early ({report.stopped_early}) before any usable image was found for {report.gun}.")
        return f"No usable images found for {report.gun}. Try a more specific name."
    text = f"{report.placed} images sorted for {report.gun}."
    if report.stopped_early:
        text = ("Stopped by you: " if report.stopped_early == "stopped by the user" else f"Stopped early ({report.stopped_early}): ") + text[0].lower() + text[1:]
    if report.skipped_sites:
        text += f" Limited or skipped for this run: {', '.join(sorted(report.skipped_sites))} (listed in the failed-sites file)."
    if report.board_cut:
        text += f" {report.board_cut} more good ones are in the extra folder."
    if report.board_size and report.placed < report.board_size:
        text += f" Only {report.placed} confident matches found for {report.gun} (of the {report.board_size} asked for; weak matches are never added)."
    if report.origin_note:
        text += f" Origin {report.origin_note}."
    if getattr(report, "not_listed", ""):
        text += " " + report.not_listed
    if getattr(report, "small_auto", 0):
        text += " Few full-size pictures were found, so smaller sharp ones were added."
    if report.corrected_name:
        text += f" Searched for \"{report.corrected_name}\" (a typo in the name was repaired)."
    if report.unsafe:
        text += f" {report.unsafe} removed by the content filter."
    if report.expanded_pages:
        text += " " + funnel.expansion_line(report)
    if report.filters_off:
        text += " " + filters.off_line(report.filters_off)
    if report.patent_note:
        text += " " + report.patent_note
    if getattr(report, "partial", False):
        text += " " + notices.PARTIAL
    for note in notices.engine_notices(report.engine_health):  # a search engine limited us this run: say so and what it means
        text += " " + note
    if report.pur_path is None:
        text += f" Board not written; see folder {report.out_dir}."
    else:
        text += " " + notices.PUREREF_TIP  # (0.20.6: the last sentence of the finish message)
    return text


# ---- the finish block of the window (0.24, note F): one fact per line, a grey label on the left and plain text on the right --------------------------------------------------

GAME_ONLY_PLACED, GAME_ONLY_MIN, GAME_ONLY_RATIO = 15, 30, 3  # a board of at most 15 pictures, with at least 30 game pages / pictures dropped and 3 times as many as were placed
TIP_LINE = "Select any picture in PureRef and press Ctrl+Shift+O to open its page."


def finish_rows(report: RunReport) -> tuple[str, list[tuple[str, str]]]:
    """(the headline, [(label, text)]) of a finished run. A line is there only when it has something to say: no "Filters off" when none is off, no "Search" when every engine worked."""
    if getattr(report, "offline", False):
        head = connectivity.lost_text(getattr(report, "offline_percent", None)) if report.placed == 0 else f"{report.placed} pictures for {report.gun}"
    elif report.placed == 0 and getattr(report, "patents_only", False):
        head = f"No patent drawings found for {report.gun}."
    elif report.placed == 0:
        head = f"No usable pictures found for {report.gun}. Try a more specific name." if not report.stopped_early else f"Stopped early before any usable picture was found for {report.gun}."
    else:
        head = f"{report.placed} pictures for {report.gun}"
    rows: list[tuple[str, str]] = []
    if getattr(report, "offline", False):
        rows.append(("Connection", connectivity.lost_text(getattr(report, "offline_percent", None)) + " The board was written from what had been found so far."))
    elif report.stopped_early:
        rows.append(("Stopped", "Stopped by you: the board was written from what had been found so far." if report.stopped_early == "stopped by the user" else f"{report.stopped_early}: the board was written from what had been found so far."))
    if getattr(report, "partial", False):
        rows.append(("Note", notices.PARTIAL))
    if funnel.ambiguity_note(report):
        rows.append(("Name", funnel.ambiguity_note(report)))  # (0.28.8) plain words, no popup
    if report.skipped_sites:
        rows.append(("Limited sites", ", ".join(sorted(report.skipped_sites)) + " (see the failed-sites list)"))
    if report.filters_off:
        names = filters.off_names(report.filters_off)
        if names:
            rows.append(("Filters off", ", ".join(filters.LABELS[f] for f in names) + (" (pictures may be graphic)" if "graphic" in names else "")))
    if getattr(report, "wikimedia_slowed", False):
        rows.append(("Wikimedia", wikimedia.NOTE))
    engine = [] if (report.stopped_early or getattr(report, "offline", False)) else notices.engine_notices(report.engine_health)  # (0.28) a stopped or offline run never blames the engines
    if engine:
        rows.append(("Search", " ".join(engine)))
    if getattr(report, "not_listed", ""):
        rows.append(("Name", report.not_listed))
    if report.corrected_name:
        rows.append(("Name", f"Searched for \"{report.corrected_name}\" (a typo in the name was repaired)."))
    if report.origin_note:
        rows.append(("Origin", report.origin_note))
    if report.patent_note:
        rows.append(("Patents", report.patent_note))
    if getattr(report, "archive_docs", None):
        rows.append(("Archive", f"{len(report.archive_docs)} documents from the Internet Archive were offered (rights: " + "; ".join(sorted({r.split(': ', 1)[-1] for _, _, r in report.archive_docs}))[:160] + ")."))
    if getattr(report, "small_auto", 0):
        rows.append(("Small pictures", "Few full-size pictures were found, so smaller sharp ones were added."))
    if report.board_cut:
        rows.append(("Extra", f"{report.board_cut} more good pictures are in the extra folder."))
    games = report.blocked_games + report.game_ocr + report.game_ui + report.game_image
    real_like = report.placed + report.board_cut + report.wrong_gun + report.skipped_small + report.peek_small  # (0.26) pictures that were not games: the ones dropped as too small or as "not the right gun" count too, not only the placed ones
    if report.placed <= GAME_ONLY_PLACED and games >= GAME_ONLY_MIN and games >= GAME_ONLY_RATIO * max(1, real_like):  # 0.24.1 (note Y.4c): an item that is nearly all video-game pages
        rows.append(("Note", "This item appears mostly in video games; few real photos were found."))
    if report.board_size and 0 < report.placed < report.board_size:
        rows.append(("Matches", f"Only {report.placed} confident matches found (of the {report.board_size} asked for; weak matches are never added)."))
    if report.pur_path is None and report.placed:
        rows.append(("Board", f"not written; see folder {report.out_dir}."))
    elif report.pur_path is not None:
        rows.append(("Tip", TIP_LINE))
    return head, rows


def finish_html(report: RunReport) -> str:
    """The same block as small HTML for the status label (a grey label column, the plain text beside it, the headline larger)."""
    return _block_html(*finish_rows(report))


def error_html(message: str) -> str:
    return _block_html("Something went wrong", [("Detail", message)] if message else [])


def _block_html(head: str, rows: list[tuple[str, str]]) -> str:
    import html

    e = html.escape
    table = "".join(f"<tr><td style='color:#888888; padding-right:12px' valign='top'>{e(label)}</td><td>{e(text)}</td></tr>" for label, text in rows)
    return f"<div style='font-size:14pt'>{e(head)}</div>" + (f"<table cellspacing='0' cellpadding='2'>{table}</table>" if rows else "")
