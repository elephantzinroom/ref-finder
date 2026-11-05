r"""The "Save debug files" button (0.21.2, H4): ONE click zips the last run's five debug files - summary, debug log, failed-sites list, debug.csv and sources.csv - into
Documents\WeaponReferenceFinder\<run>_debug-files.zip. Nothing else is added but the note of the last crash of a picture library, if there was one (no settings, no pictures, no board) and nothing is opened or sent anywhere; the zip is the
user's to attach to a message when something went wrong. The files hold addresses of web pages and the gun's name, no personal data."""

from __future__ import annotations

import time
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


def crash_files(cache_dir=None) -> dict[str, str]:
    """The last confirmed crash of the picture libraries (crash trace + the pictures being decoded) and the poison list, as text; empty when there was none."""
    from wrf import breadcrumb, paths

    try:
        return breadcrumb.bundle_files(cache_dir or paths.cache_dir())
    except Exception:
        return {}


def make(run_dir: Path | None, folder: Path | None = None, cache_dir=None) -> Path | None:
    """The zip of the run's debug files (plus the last crash note, when there is one), or None when there is nothing to put in."""
    files = files_of(run_dir)
    extra = crash_files(cache_dir)
    if not files and not extra:
        return None
    folder = folder or default_folder()
    folder.mkdir(parents=True, exist_ok=True)
    stem = files[0].name.split("_summary")[0].split("_debug")[0].split("_failed")[0].split("_sources")[0] if files else time.strftime("run_%Y-%m-%d_%H%M%S")
    target = folder / f"{stem}_debug-files.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
        for name, text in extra.items():
            z.writestr(name, text)
    return target
