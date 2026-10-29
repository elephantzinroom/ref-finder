"""The filters the user may switch off, and one option to switch ON (video frames). Everything else is always on.

graphic: blood, injury, dead bodies, nudity (CLIP content filter). Allowed images stay on the board.
stock:   stock-photo sites and watermarked preview URLs. Allowed ones are no longer blocked.
blurry:  images below the sharpness floor. Allowed ones are kept but rank below every sharp image.
small:   pictures under 1200 px on the long side. Allowed (filter off): sharp pictures down to 800 px are kept and rank below every full-size one.
accessories: pouches, holsters, bayonets, slings, cleaning kits, tools, caps / covers, cases (magazines are NOT accessories). Allowed ones are
         kept in the last board section "Accessories".
patents: an opt-in too (E3): drawing sheets of patents of the gun's maker, from the index that ships with the app, in their own board section.
clean:   R27: every picture is opened and saved again by the app (on by default; in the list = switched OFF, the originals stay as downloaded).
pdf_link: R27 opt-in token: PDF manuals are linked, not saved (the window's "PDF manuals" dropdown).
attachments: an opt-in too (R8): the attachments typical for the gun (PSO-1 for the SVD) are searched and put in an "Attachments" section of at most config.ATTACH_CAP pictures; off by default.
video:   NOT a filter but an opt-in: in the list means "Include video frames" (free archives that allow downloading, plus the user's own files); off by default.
Always on, no switch: airsoft/replicas, games/renders, collages, below 800 px, broken, duplicates.
"""

from __future__ import annotations

FILTERS = ("graphic", "stock", "blurry", "small", "accessories", "video", "patents", "attachments", "clean", "pdf_link")
OPT_IN = ("video", "patents", "attachments", "pdf_link")  # in `allow` = switched ON (the others: in `allow` = filter switched OFF)
LABELS = {
    "graphic": "sensitive content filter",
    "stock": "stock photo filter",
    "blurry": "blurry image filter (blurry ones ranked last)",
    "small": "small picture filter (sharp pictures down to 800 px allowed, ranked below the full-size ones)",
    "accessories": "accessories filter (kept in their own last section)",
    "video": "video frames",
    "patents": "patent drawings",
    "attachments": "attachments on gun boards",
    "clean": "re-saving pictures as clean copies",
    "pdf_link": "PDF manuals as links only",
}


def parse(text: str) -> frozenset[str]:
    """"graphic,blurry" -> {"graphic", "blurry"}. "" or "none" -> nothing allowed. Raises ValueError."""
    names = [t.strip().lower() for t in text.split(",") if t.strip()]
    if names == ["none"]:
        return frozenset()
    bad = [n for n in names if n not in FILTERS]
    if bad:
        raise ValueError(f"unknown filter {', '.join(bad)} (choose from {', '.join(FILTERS)})")
    return frozenset(names)


def off_names(allowed) -> list[str]:
    """The filters switched OFF, in FILTERS order (the opt-in video option is not a filter)."""
    return [f for f in FILTERS if f in set(allowed or ()) and f not in OPT_IN]


def small_line(report) -> str:
    """With the small-pictures filter off: how many of the board's pictures are under 1200 px (ranked below the full-size ones), else ""."""
    if "small" not in set(getattr(report, "filters_off", ()) or ()):
        return ""
    return f"Small pictures: {report.small_kept} of the board's pictures are 800-1199 px (ranked below the full-size ones)."


def off_line(allowed) -> str:
    """One plain line for summaries, or "" when every filter is on."""
    from wrf import notices

    names = [LABELS[f] for f in off_names(allowed)]
    if not names:
        return ""
    return "Filters switched off: " + ", ".join(names) + "." + (" " + notices.GRAPHIC_NOTE if "graphic" in set(allowed or ()) else "")
