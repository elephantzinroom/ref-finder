"""Write the sorted board to disk: section folders and sources.csv (SPEC "Output").

Layout: <out_dir>/<section>/<NN>_<domain>.<ext> and <out_dir>/sources.csv.
Images are copied from the cache for the artist's own reference; never re-hosted.
"""

from __future__ import annotations

import csv
import re
import shutil
from pathlib import Path

from wrf import museums, runfiles
from wrf.models import ImageRecord
from wrf.sorter import SECTIONS

CSV_COLUMNS = [
    "file", "section", "rank", "score", "image_url", "page_url", "domain", "video_url", "timestamp",
    "license", "credit", "fetched_via", "label",
]  # video_url + timestamp (seconds) are filled only for frames taken from a video


def slugify(name: str) -> str:
    """'Glock 17 Gen 4' -> 'glock-17-gen-4' (safe folder name, never empty)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "gun"


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", text).strip("._") or "unknown"


SIDE_WORDS = {"side:right": "right-side", "side:left": "left-side", "side:other": "no-side", "side:left_hand": "left-hand-model"}  # the side rows (R6) in file names and sources.csv


def plain_label(label: str) -> str:
    return SIDE_WORDS.get(label, label)


def file_name(rank: int, domain: str, source: Path, label: str = "") -> str:
    """NN_domain.ext, or NN_label_domain.ext when the picture has a sub-label (the wear condition of a condition search, right-side / left-side / no-side)."""
    tag = f"{_safe(plain_label(label))}_" if label else ""
    return f"{rank:02d}_{tag}{_safe(domain)}{source.suffix.lower() or '.jpg'}"


DIR_NAMES = {"diagrams": "Diagrams & manuals", "patents": "Patents"}  # folder names that differ from the section key (the source PDFs are saved next to the page images)
MANUALS_DIR = DIR_NAMES["diagrams"]
EXTRA_DIR = "extra"  # images that passed every filter but did not fit the board size


def folder_name(section: str) -> str:
    return DIR_NAMES.get(section, section)


def export_folders(
    board: dict[str, list[ImageRecord]],
    out_dir: Path,
    extras: dict[str, list[ImageRecord]] | None = None,
) -> list[dict]:
    """Copy ranked images into section folders; return one CSV row per file.

    `extras` (good images beyond the board size) go to extra/<section>/ and get CSV rows with
    section "extra:<section>". They are NOT on the board. Only this tool's own folders are
    cleared first, so re-running a gun never leaves stale images behind and never touches other
    files in `out_dir`.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in SECTIONS:
        shutil.rmtree(out_dir / folder_name(name), ignore_errors=True)
    shutil.rmtree(out_dir / EXTRA_DIR, ignore_errors=True)
    rows: list[dict] = []
    groups = [(name, Path(folder_name(name)), name, board.get(name, [])) for name in SECTIONS]
    groups += [
        (name, Path(EXTRA_DIR) / folder_name(name), f"extra:{name}", (extras or {}).get(name, [])) for name in SECTIONS
    ]
    for name, folder, label, records in groups:
        for rec in records:
            src = Path(rec.path)
            rel = folder / file_name(rec.placement.rank, rec.candidate.domain, src, rec.placement.label)
            (out_dir / folder).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, out_dir / rel)
            cand = rec.candidate
            is_frame = cand.timestamp is not None
            licence, credit = museums.attribution(cand)
            rows.append(
                {
                    "file": rel.as_posix(),
                    "section": label,
                    "rank": rec.placement.rank,
                    "score": rec.placement.score,
                    "image_url": cand.original_url or cand.image_url,
                    "page_url": cand.page_url or "",
                    "domain": cand.domain,
                    "video_url": cand.page_url if is_frame else "",
                    "timestamp": round(cand.timestamp, 1) if is_frame else "",
                    "license": licence,
                    "credit": credit,
                    "fetched_via": cand.via or "original",
                    "label": plain_label(rec.placement.label),
                }
            )
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def export_all(
    board: dict[str, list[ImageRecord]],
    out_dir: Path,
    extras: dict[str, list[ImageRecord]] | None = None,
    stem: str | None = None,
) -> list[dict]:
    rows = export_folders(board, out_dir, extras)
    write_csv(rows, out_dir / runfiles.name(stem, "sources"))
    return rows


def write_summary(lines: list[str], out_dir: Path, stem: str | None = None) -> Path:
    """The run's funnel and counts as a plain text file next to the board."""
    path = out_dir / runfiles.name(stem, "summary")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path
