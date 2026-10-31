"""The "Save debug files" button (0.21.2, H4): ONE click zips the last run's five debug files - summary, debug log, failed-sites list, debug.csv and sources.csv - into
Documents\WeaponReferenceFinder\<run>_debug-files.zip. Nothing else is added (no settings, no pictures, no board) and nothing is opened or sent anywhere; the zip is the
user's to attach to a message when something went wrong. The files hold addresses of web pages and the gun's name, no personal data."""

from __future__ import annotations

import zipfile
from pathlib import Path

from wrf import runfiles

KINDS = ("summary", "debug_log", "failed", "debug_csv", "sources")


def files_of(run_dir: Path | None) -> list[Path]:
    """The five files of the newest run in `run_dir` that exist (the same run: they share the run's name stem)."""
    summary = runfiles.find(run_dir, "summary") if run_dir else None
    if summary is None:
        return []
    stem = summary.name[: -len(runfiles.SUFFIX["summary"])] if summary.name.endswith(runfiles.SUFFIX["summary"]) else ""
    out = []
    for kind in KINDS:
        f = (run_dir / runfiles.name(stem, kind)) if stem else runfiles.find(run_dir, kind)
        if f is not None and f.is_file():
            out.append(f)
    return out


def default_folder() -> Path:
    return Path.home() / "Documents" / "WeaponReferenceFinder"


def make(run_dir: Path | None, folder: Path | None = None) -> Path | None:
    """The zip of the run's debug files, or None when the run has none."""
    files = files_of(run_dir)
    if not files:
        return None
    folder = folder or default_folder()
    folder.mkdir(parents=True, exist_ok=True)
    stem = files[0].name.split("_summary")[0].split("_debug")[0].split("_failed")[0].split("_sources")[0]
    target = folder / f"{stem}_debug-files.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
    return target
