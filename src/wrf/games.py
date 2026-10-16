"""Image layer of the video game / 3D render filter (text layer: blocklist.py)."""

from __future__ import annotations

from wrf import config
from wrf.models import ImageRecord


def is_game(record: ImageRecord, threshold: float = config.GAME_MAX) -> bool:
    return record.scores.game >= threshold


def split_games(
    records: list[ImageRecord], threshold: float = config.GAME_MAX
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (photo-looking, likely game/render images), both in input order."""
    keep: list[ImageRecord] = []
    games: list[ImageRecord] = []
    for rec in records:
        (games if is_game(rec, threshold) else keep).append(rec)
    return keep, games
