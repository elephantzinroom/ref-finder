"""Collapse near-identical images with a perceptual hash (pHash)."""

from __future__ import annotations

from wrf import config

from collections.abc import Callable
from pathlib import Path

import imagehash
from PIL import Image

from wrf.models import ImageRecord

# 64-bit pHash: same picture re-encoded/resized lands at 0-4; unrelated photos at 20+.
MAX_DISTANCE = config.DEDUPE_MAX_DISTANCE


def phash(path: Path) -> imagehash.ImageHash:
    from wrf import breadcrumb

    breadcrumb.mark(path)
    with Image.open(path) as im:
        return imagehash.phash(im)


def collapse(
    records: list[ImageRecord],
    max_distance: int = MAX_DISTANCE,
    is_mainstream: Callable[[ImageRecord], bool] | None = None,
    is_open: Callable[[ImageRecord], bool] | None = None,
) -> tuple[list[ImageRecord], dict[str, str]]:
    """Keep one image per duplicate group.

    Winner = a copy from a non-mainstream site if there is one (always, even if the
    mainstream copy is larger or came first), then most pixels, then earliest in the input
    list. Among equals on that rule an open-licence copy (`is_open`) wins before size. Returns (kept in input order, {dropped image_url: kept image_url}). Records need
    `path`, `width`, `height`; ones whose hash cannot be computed are kept untouched.
    """
    flag = [bool(is_mainstream(r)) if is_mainstream else False for r in records]
    openness = [bool(is_open(r)) if is_open else False for r in records]
    hashes: dict[int, imagehash.ImageHash] = {}
    for i, rec in enumerate(records):
        try:
            hashes[i] = phash(Path(rec.path))
        except Exception:
            continue

    def better(a: int, b: int) -> bool:
        """True if record a should win over record b."""
        if flag[a] != flag[b]:
            return not flag[a]  # the other site's copy always beats a mainstream copy
        if openness[a] != openness[b]:
            return openness[a]  # an open licence beats a bigger copy under a closed one
        pa = records[a].width * records[a].height
        pb = records[b].width * records[b].height
        return pa > pb or (pa == pb and a < b)

    winners: list[int] = []  # indices of group representatives
    dropped: dict[int, int] = {}  # loser index -> winner index
    for i in range(len(records)):
        if i not in hashes:
            winners.append(i)
            continue
        match = next(
            (w for w in winners if w in hashes and hashes[w] - hashes[i] <= max_distance), None
        )
        if match is None:
            winners.append(i)
        elif better(i, match):
            winners[winners.index(match)] = i
            dropped[match] = i
            for loser, w in dropped.items():  # re-point earlier losers at the new winner
                if w == match:
                    dropped[loser] = i
        else:
            dropped[i] = match

    kept = [records[i] for i in sorted(winners)]
    report = {records[l].candidate.image_url: records[w].candidate.image_url for l, w in dropped.items()}
    return kept, report
