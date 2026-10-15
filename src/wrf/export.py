"""Write the sorted board to disk: section folders and sources.csv (SPEC "Output").

Layout: <out_dir>/<section>/<NN>_<domain>.<ext> and <out_dir>/sources.csv.
Images are copied from the cache for the artist's own reference; never re-hosted.
"""

from __future__ import annotations

import csv
import re
import shutil
from pathlib import Path

from wrf.models import ImageRecord
from wrf.sorter import SECTIONS

CSV_COLUMNS = [
    "file", "section", "rank", "score", "image_url", "page_url", "domain", "video_url", "timestamp",
]  # video_url + timestamp (seconds) are filled only for frames taken from a video


def slugify(name: str) -> str:
    """'Glock 17 Gen 4' -> 'glock-17-gen-4' (safe folder name, never empty)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "gun"


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", text).strip("._") or "unknown"


def file_name(rank: int, domain: str, source: Path) -> str:
    return f"{rank:02d}_{_safe(domain)}{source.suffix.lower() or '.jpg'}"


def export_folders(board: dict[str, list[ImageRecord]], out_dir: Path) -> list[dict]:
    """Copy ranked images into section folders; return one CSV row per file.

    Only this tool's own section folders are cleared first, so re-running a gun never
    leaves stale images behind and never touches other files in `out_dir`.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in SECTIONS:
        shutil.rmtree(out_dir / name, ignore_errors=True)
    rows: list[dict] = []
    for name in SECTIONS:
        for rec in board.get(name, []):
            src = Path(rec.path)
            rel = Path(name) / file_name(rec.placement.rank, rec.candidate.domain, src)
            (out_dir / name).mkdir(exist_ok=True)
            shutil.copyfile(src, out_dir / rel)
            cand = rec.candidate
            is_frame = cand.timestamp is not None
            rows.append(
                {
                    "file": rel.as_posix(),
                    "section": name,
                    "rank": rec.placement.rank,
                    "score": rec.placement.score,
                    "image_url": cand.image_url,
                    "page_url": cand.page_url or "",
                    "domain": cand.domain,
                    "video_url": cand.page_url if is_frame else "",
                    "timestamp": round(cand.timestamp, 1) if is_frame else "",
                }
            )
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def export_all(board: dict[str, list[ImageRecord]], out_dir: Path) -> list[dict]:
    rows = export_folders(board, out_dir)
    write_csv(rows, out_dir / "sources.csv")
    return rows
