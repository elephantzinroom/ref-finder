"""Plain-text helpers of the window (no Qt needed): progress message -> percent, the one-sentence run summary, filter checkbox texts.
Re-exported by ui.py."""

from __future__ import annotations

from wrf import filters, funnel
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
    "graphic": "Remove graphic content (blood, injuries)",
    "stock": "Remove stock photo sites",
    "blurry": "Remove blurry images (unchecked: kept, ranked last)",
    "accessories": "Remove accessories: pouches, holsters, bayonets, slings, cases, cleaning kits (unchecked: kept in a last section)",
}

def stage_percent(message: str) -> int | None:
    """Map a pipeline progress message to 0-100, or None if it is not a known stage."""
    for prefix, percent in _STAGES:
        if message.startswith(prefix):
            return percent
    return None

def summary(report: RunReport) -> str:
    """One plain sentence about what the run produced."""
    if report.placed == 0:
        if report.stopped_early:
            return f"Stopped early ({report.stopped_early}) before any usable image was found for {report.gun}."
        return f"No usable images found for {report.gun}. Try a more specific name."
    text = f"{report.placed} images sorted for {report.gun}."
    if report.stopped_early:
        text = f"Stopped early ({report.stopped_early}): " + text[0].lower() + text[1:]
    if report.skipped_sites:
        text += f" Limited or skipped for this run: {', '.join(sorted(report.skipped_sites))} (listed in failed_downloads.txt)."
    if report.board_cut:
        text += f" {report.board_cut} more good ones are in the extra folder."
    if report.board_size and report.placed < report.board_size:
        text += f" Only {report.placed} confident matches found for {report.gun} (of the {report.board_size} asked for; weak matches are never added)."
    if report.origin_note:
        text += f" Origin {report.origin_note}."
    if report.corrected_name:
        text += f" Searched for \"{report.corrected_name}\" (a typo in the name was repaired)."
    if report.unsafe:
        text += f" {report.unsafe} removed by the content filter."
    if report.expanded_pages:
        text += " " + funnel.expansion_line(report)
    if report.filters_off:
        text += " " + filters.off_line(report.filters_off)
    if report.pur_path is None:
        text += f" Board not written; see folder {report.out_dir}."
    return text
