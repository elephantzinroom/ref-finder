"""Image layer of the video game / 3D render filter (text layer: blocklist.py)."""

from __future__ import annotations

from wrf import config
from wrf.models import ImageRecord


THUMBNAIL_HOSTS = ("ytimg.com", "youtube.com", "ggpht.com")


def _host_is(host: str, listed) -> bool:
    return any(host == d or host.endswith("." + d) for d in listed)


def limit_for(record: ImageRecord, threshold: float = config.GAME_MAX) -> float:
    """The render limit of one picture (R7): none on a trusted photo site (auction houses, museums, known gun sites), the stricter GAME_THUMB_MAX for a YouTube
    thumbnail and for a page whose text mentions a game, the general `threshold` for everything else."""
    from wrf import blocklist

    c = getattr(record, "candidate", None)
    if c is None:
        return threshold
    hosts = {blocklist.host_of(c.image_url), blocklist.host_of(c.page_url), (c.domain or "").lower()} - {""}
    if any(_host_is(h, config.TRUSTED_PHOTO_DOMAINS) for h in hosts):
        return 2.0  # never
    if any(_host_is(h, THUMBNAIL_HOSTS) for h in hosts) or blocklist.game_hits(c.title or "") > 0:
        return min(threshold, config.GAME_THUMB_MAX)
    return threshold


def is_game(record: ImageRecord, threshold: float = config.GAME_MAX) -> bool:
    return record.scores.game >= limit_for(record, threshold)


def split_games(
    records: list[ImageRecord], threshold: float = config.GAME_MAX
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (photo-looking, likely game/render images), both in input order."""
    keep: list[ImageRecord] = []
    games: list[ImageRecord] = []
    for rec in records:
        (games if is_game(rec, threshold) else keep).append(rec)
    return keep, games
