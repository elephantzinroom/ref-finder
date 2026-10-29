"""The names of a run's files (R16): <gun>_<YYYY-MM-DD>_<kind>, e.g. ar-15_2026-10-29_summary.txt and the board ar-15_2026-10-29.pur. A second run on the same day
adds the time (ar-15_2026-10-29_2310). Runs made before 0.20.0 keep their old names (manuals.html, run_summary.txt ...), so `find` knows both."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

SUFFIX = {"board": ".pur", "documents": "_documents.html", "patents": "_patents.html", "failed": "_failed-sites.txt", "summary": "_summary.txt",
          "debug_csv": "_debug.csv", "debug_log": "_debug-log.txt", "sources": "_sources.csv"}
OLD = {"board": None, "documents": "manuals.html", "patents": "patents.html", "failed": "failed_downloads.txt", "summary": "run_summary.txt",
       "debug_csv": "debug.csv", "debug_log": "debug_log.txt", "sources": "sources.csv"}


def new_stem(out_dir: Path, slug: str, now: datetime | None = None) -> str:
    """'<gun>_<date>', or '<gun>_<date>_<HHMM>' when a run of the same day already wrote its files into the folder."""
    now = now or datetime.now()
    stem = f"{slug}_{now:%Y-%m-%d}"
    if any(Path(out_dir).glob(f"{stem}*")) if Path(out_dir).is_dir() else False:
        stem += f"_{now:%H%M}"
    return stem


def name(stem: str | None, kind: str) -> str:
    """The file name of one kind of file; the pre-0.20.0 name when there is no stem."""
    if stem:
        return stem + SUFFIX[kind]
    return OLD[kind] or "board.pur"


def find(out_dir: Path, kind: str) -> Path | None:
    """The newest file of that kind in a run folder (new or old naming), or None."""
    folder = Path(out_dir)
    found = list(folder.glob("*" + SUFFIX[kind])) if folder.is_dir() else []
    if OLD[kind] and (folder / OLD[kind]).is_file():
        found.append(folder / OLD[kind])
    found = [f for f in found if f.is_file()]
    return max(found, key=lambda f: f.stat().st_mtime) if found else None


def newest_run(root: Path) -> Path | None:
    """The run folder (one per gun) under the output folder whose summary file is the newest."""
    best, best_time = None, -1.0
    for folder in Path(root).iterdir() if Path(root).is_dir() else []:
        summary = find(folder, "summary") if folder.is_dir() else None
        if summary is not None and summary.stat().st_mtime > best_time:
            best, best_time = folder, summary.stat().st_mtime
    return best


def log_files(out_dir: Path | None) -> dict[str, Path | None]:
    """What the Logs window offers for a run folder: {"documents": Path | None, "patents": ..., "failed": ...}."""
    return {kind: (find(out_dir, kind) if out_dir else None) for kind in ("documents", "patents", "failed")}
