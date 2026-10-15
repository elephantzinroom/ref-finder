"""Image layer of the airsoft / toy / replica filter (text layer: blocklist.py)."""

from __future__ import annotations

from wrf import config
from wrf.models import ImageRecord


def is_fake(record: ImageRecord, threshold: float = config.FAKE_MAX) -> bool:
    return record.scores.fake >= threshold


def split_fakes(
    records: list[ImageRecord], threshold: float = config.FAKE_MAX
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (real-looking, likely fakes), both in input order."""
    real: list[ImageRecord] = []
    fakes: list[ImageRecord] = []
    for rec in records:
        (fakes if is_fake(rec, threshold) else real).append(rec)
    return real, fakes
