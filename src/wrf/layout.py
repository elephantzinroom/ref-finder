"""Drop collages, infographics, multi-gun comparisons and text-heavy images.

Scored by CLIP in classify.py (`Scores.collage`); this module only decides. Unlike the
content filter these files stay in the cache (they are harmless, just not useful).
"""

from __future__ import annotations

from wrf import config
from wrf.models import ImageRecord


def is_collage(record: ImageRecord, threshold: float = config.COLLAGE_MAX) -> bool:
    if record.candidate.source == "poster":  # a C&Rsenal gallery poster (3-4 views of ONE gun on a card, site_index.py): a collage by looks, a reference picture by design
        return False
    return record.scores.collage >= threshold


def split_collages(
    records: list[ImageRecord], threshold: float = config.COLLAGE_MAX
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (single-gun images, collages), both in input order."""
    keep: list[ImageRecord] = []
    drop: list[ImageRecord] = []
    for rec in records:
        (drop if is_collage(rec, threshold) else keep).append(rec)
    return keep, drop
