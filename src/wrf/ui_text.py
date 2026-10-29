"""Plain-text helpers of the window (no Qt needed): progress message -> percent, the one-sentence run summary, filter checkbox texts.
Re-exported by ui.py."""

from __future__ import annotations

from wrf import filters, funnel, notices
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
    "small": "Hide small pictures",
    "accessories": "Hide accessories",
    "video": "Include video frames",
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
    "video": "Adds still frames from free video archives and any video files you add.",
    "clean": "Every picture on the board is opened and saved again by the app, which removes anything hidden in the original file and its metadata (camera data, location). Slightly slower, and boards use a bit more disk space.",
    "attachments": "Also looks for the optics, suppressors and lights typical for the gun and shows up to 10 of them in their own section.",
}

PDF_TEXT = ("Save PDFs and link them", "Link only, don't save")  # the "PDF manuals" dropdown (R27), in settings order (save, link)
PDF_TIP = "PDFs from unknown sites can be unsafe: open saved ones at your own risk. Link only keeps the links in the documents page and saves no PDF; the board's drawing pages are always clean pictures made by the app."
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
    if report.placed == 0:
        if report.stopped_early:
            return f"Stopped early ({report.stopped_early}) before any usable image was found for {report.gun}."
        return f"No usable images found for {report.gun}. Try a more specific name."
    text = f"{report.placed} images sorted for {report.gun}."
    if report.stopped_early:
        text = f"Stopped early ({report.stopped_early}): " + text[0].lower() + text[1:]
    if report.skipped_sites:
        text += f" Limited or skipped for this run: {', '.join(sorted(report.skipped_sites))} (listed in the failed-sites file)."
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
    if report.video_note:
        text += " " + report.video_note
    if report.patent_note:
        text += " " + report.patent_note
    for note in notices.engine_notices(report.engine_health):  # a search engine limited us this run: say so and what it means
        text += " " + note
    if report.pur_path is None:
        text += f" Board not written; see folder {report.out_dir}."
    return text
