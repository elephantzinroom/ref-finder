"""Trusted YouTube channels (0.23, note T): the Serbian gun channel DumDum (https://www.youtube.com/@DumDum_channel, channel ID UCMZEuTMCBpxBf2cxFUA0GIQ) popularises firearms,
reviews pistols, rifles and Kalashnikovs. Only its THUMBNAILS count: when one turns up in the results of the "<gun> DumDum" query (or any query) it
is marked with the channel as its credit, which ranks it above ordinary results (credits.is_priority). The thumbnail keeps every normal check. The name "DumDum" alone clashes
with other things, so (0.24.1) the NAME never counts: a result is the channel's only when a YouTube address or the result's text carries the channel ID or the handle @DumDum_channel."""

from __future__ import annotations

from wrf.models import Candidate

CHANNEL_ID = "UCMZEuTMCBpxBf2cxFUA0GIQ"
CREDIT = "DumDum (YouTube channel)"
_YOUTUBE = ("youtube.com", "youtu.be", "ytimg.com")


def is_dumdum(c: Candidate) -> bool:
    hosts = " ".join(filter(None, [c.domain or "", c.page_url or "", c.image_url or ""])).lower()
    if not any(h in hosts for h in _YOUTUBE):
        return False
    text = hosts + " " + (c.title or "").lower()
    return CHANNEL_ID.lower() in text or "@dumdum_channel" in text


def mark(cands: list[Candidate]) -> int:
    """Credit the DumDum thumbnails in a list of candidates; returns how many."""
    n = 0
    for c in cands:
        if not c.credit and is_dumdum(c):
            c.credit = CREDIT
            n += 1
    return n
