"""Image layer of the airsoft / toy / replica filter (text layer: blocklist.py).

0.20.6: how a picture LOOKS never drops it on its own (real pictures of real SIG516 / M16 guns were thrown away at 0.85-0.90):
  * a picture from a trusted photo site (trusted.py) skips the check completely;
  * elsewhere a picture over the limit is dropped only when its page text agrees (toy / airsoft / replica words in the title, addresses or domain)
    or the look score is FAKE_SURE (0.97) or higher;
  * otherwise it is KEPT and ranked lower (`scores.look_soft`)."""

from __future__ import annotations

from wrf import blocklist, config, trusted
from wrf.models import ImageRecord


def text_agrees(record: ImageRecord) -> bool:
    return blocklist.check(record.candidate) in (blocklist.AIRSOFT_DOMAIN, blocklist.AIRSOFT_TEXT)


def verdict(record: ImageRecord, threshold: float = config.FAKE_MAX) -> str:
    """"keep" | "soft" (kept, ranked lower) | "drop"."""
    s = record.scores.fake
    if s < threshold or trusted.is_trusted(record.candidate):
        return "keep"
    if s >= config.FAKE_SURE or text_agrees(record):
        return "drop"
    return "soft"


def is_fake(record: ImageRecord, threshold: float = config.FAKE_MAX) -> bool:
    return verdict(record, threshold) == "drop"


def split_fakes(
    records: list[ImageRecord], threshold: float = config.FAKE_MAX
) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """Return (kept, likely fakes), both in input order; a kept picture over the limit is marked `look_soft`."""
    real: list[ImageRecord] = []
    fakes: list[ImageRecord] = []
    for rec in records:
        v = verdict(rec, threshold)
        if v == "drop":
            fakes.append(rec)
            continue
        if v == "soft":
            rec.scores.look_soft = max(rec.scores.look_soft, rec.scores.fake)
        real.append(rec)
    return real, fakes
