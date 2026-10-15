"""Content safety filter: drop blood, gore, injury, dead bodies and nudity.

Scoring happens in classify.py (same CLIP embeddings, no second pass). This module only
decides and cleans up. Flagged images are removed from the cache so they are never saved,
exported or put on the board. Always on; there is deliberately no setting.
"""

from __future__ import annotations

from pathlib import Path

from wrf import config
from wrf.models import ImageRecord


def is_unsafe(
    record: ImageRecord,
    threshold: float = config.UNSAFE_MAX,
    blood_threshold: float = config.BLOOD_MAX,
) -> bool:
    """Flagged by either the broad score (gore, injury, dead body, nudity) or blood."""
    return record.scores.unsafe >= threshold or record.scores.blood >= blood_threshold


def split_unsafe(
    records: list[ImageRecord],
    threshold: float = config.UNSAFE_MAX,
    blood_threshold: float = config.BLOOD_MAX,
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (safe, flagged), both in input order."""
    safe: list[ImageRecord] = []
    flagged: list[ImageRecord] = []
    for rec in records:
        (flagged if is_unsafe(rec, threshold, blood_threshold) else safe).append(rec)
    return safe, flagged


def discard_files(records: list[ImageRecord]) -> int:
    """Delete the cached files of flagged records. Returns how many files were removed."""
    removed = 0
    for rec in records:
        if rec.path is None:
            continue
        try:
            Path(rec.path).unlink()
            removed += 1
        except FileNotFoundError:
            pass
        rec.path = None
    return removed
