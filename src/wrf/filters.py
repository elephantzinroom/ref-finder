"""The four filters the user may switch off (everything else is always on).

graphic: blood, injury, dead bodies, nudity (CLIP content filter). Allowed images stay on the board.
stock:   stock-photo sites and watermarked preview URLs. Allowed ones are no longer blocked.
blurry:  images below the sharpness floor. Allowed ones are kept but rank below every sharp image.
accessories: pouches, holsters, bayonets, slings, cleaning kits, tools, caps / covers, cases (magazines are NOT accessories). Allowed ones are
         kept in the last board section "Accessories".
Always on, no switch: airsoft/replicas, games/renders, collages, too small, broken, duplicates.
"""

from __future__ import annotations

FILTERS = ("graphic", "stock", "blurry", "accessories")
LABELS = {
    "graphic": "sensitive content filter",
    "stock": "stock photo filter",
    "blurry": "blurry image filter (blurry ones ranked last)",
    "accessories": "accessories filter (kept in their own last section)",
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


def off_line(allowed) -> str:
    """One plain line for summaries, or "" when every filter is on."""
    from wrf import notices

    names = [LABELS[f] for f in FILTERS if f in set(allowed or ())]
    if not names:
        return ""
    return "Filters switched off: " + ", ".join(names) + "." + (" " + notices.GRAPHIC_NOTE if "graphic" in set(allowed or ()) else "")
