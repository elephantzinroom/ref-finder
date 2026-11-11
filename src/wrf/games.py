"""Image layer of the video game / 3D render filter (text layer: blocklist.py)."""

from __future__ import annotations

from wrf import blocklist, config, trusted
from wrf.models import ImageRecord


THUMBNAIL_HOSTS = ("ytimg.com", "youtube.com", "ggpht.com")


def _host_is(host: str, listed) -> bool:
    return any(host == d or host.endswith("." + d) for d in listed)


def limit_for(record: ImageRecord, threshold: float = config.GAME_MAX) -> float:
    """The render limit of one picture: none on a trusted photo site (trusted.py), the stricter GAME_THUMB_MAX for a YouTube thumbnail and for a page whose text mentions
    a game, and for everything else the general `threshold` - but (0.20.6) a picture over that limit is only DROPPED when its page text agrees or the score is
    GAME_SURE; otherwise it is kept and ranked lower (split_games)."""
    from wrf import blocklist

    c = getattr(record, "candidate", None)
    if c is None:
        return threshold
    hosts = {blocklist.host_of(c.image_url), blocklist.host_of(c.page_url), (c.domain or "").lower()} - {""}
    if any(_host_is(h, THUMBNAIL_HOSTS) for h in hosts) or blocklist.game_hits(c.title or "") > 0 or game_code_file(c):
        return min(threshold, config.GAME_THUMB_MAX)
    if trusted.is_trusted(c):
        return 2.0  # never
    return threshold


def game_code_file(c) -> bool:
    """An imfdb.org "File:" page whose name starts with a game code (File:BO6 PPSh-41, BO3, BOCW, BF4 ...): a game picture, even on a site that is otherwise trusted."""
    import re

    return bool(re.search(r"(?i)\bfile:\s*(?:bo\d|bocw|bf\d|cod|mw\d|cs ?go|gta|r6s|pubg|tarkov|eft|ghost recon)\b", c.title or ""))


def is_game(record: ImageRecord, threshold: float = config.GAME_MAX) -> bool:
    return record.scores.game >= limit_for(record, threshold)


def split_games(
    records: list[ImageRecord], threshold: float = config.GAME_MAX
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (kept, likely game/render images), both in input order. A picture over its limit is dropped when it is a YouTube thumbnail, a game page or a game-code
    file (the strict check of before), when its page text agrees (game / render words) or when the score is GAME_SURE; any other one is kept and marked `look_soft`."""
    keep: list[ImageRecord] = []
    games: list[ImageRecord] = []
    for rec in records:
        g = rec.scores.game
        weak = (g >= config.GAME_LOW and rec.scores.right_gun < config.GAME_LOW_RIGHT_MAX) or (config.GAME_BAND_MIN <= g < config.GAME_LOW and rec.scores.right_gun < config.GAME_BAND_RIGHT_MAX)
        if weak and g < threshold and rec.candidate is not None:  # (0.28) a game look from 0.6 and a right gun the app is not sure of
            games.append(rec)
            continue
        if not is_game(rec, threshold):
            keep.append(rec)
            continue
        c = rec.candidate
        if c is None:
            games.append(rec)
            continue
        hosts = {blocklist.host_of(c.image_url), blocklist.host_of(c.page_url), (c.domain or "").lower()} - {""}
        strict = any(_host_is(h, THUMBNAIL_HOSTS) for h in hosts) or blocklist.game_hits(c.title or "") > 0 or game_code_file(c)
        if strict or rec.scores.game >= config.GAME_SURE or blocklist.check(c) in (blocklist.GAME_TEXT, blocklist.GAME_DOMAIN):
            games.append(rec)
        else:
            rec.scores.look_soft = max(rec.scores.look_soft, rec.scores.game)
            keep.append(rec)
    return keep, games
