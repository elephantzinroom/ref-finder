"""The picture cache: clean-up at the end of every run, a small index of rejected pictures, and its size.

During a run every download goes to the cache folder (`images/`). When the run is over:
  * pictures that were NOT used on the board or in extra/ are deleted (the output folders already hold copies of the used ones);
  * a small index (`rejected.json`: url hash -> reason, time) remembers pictures rejected for reasons that do not depend on the gun
    (too small, broken, blurry, graphic, collage, game look, airsoft look), so a repeat run skips them without downloading them;
  * cached copies of used pictures are deleted after 7 days without use (they are copies of what is in the output folder);
  * downloaded videos are deleted (the frames taken from them are pictures like any other).
Nothing here ever touches an output folder. There is no setting: this is how the cache always behaves.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

INDEX_NAME = "rejected.json"
KEEP_USED_DAYS = 7
KEEP_REJECTED_DAYS = 90
MAX_INDEX = 100_000
# Reasons that are about the picture alone. 'wrong gun', rival, cluster, duplicate and board-size cuts depend on the search, so they are not remembered.
ALWAYS = {"broken"}
UNLESS_ALLOWED = {"blurry": "blurry", "graphic": "graphic", "accessory": "accessories", "small": "small"}  # the reason is ignored when the user switched that filter off
OTHER = {"collage", "game", "fake", "unrelated", "other_type"}


def load_index(images_dir: Path) -> dict[str, list]:
    try:
        data = json.loads((images_dir / INDEX_NAME).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def active(reason: str, allow: frozenset[str] | set[str]) -> bool:
    """Does a remembered reason still apply with the user's current filter switches?"""
    if reason in ALWAYS or reason in OTHER:
        return True
    flt = UNLESS_ALLOWED.get(reason)
    return flt is not None and flt not in allow


def skip_known(candidates: list, images_dir: Path, allow: frozenset[str] | set[str]) -> tuple[list, int]:
    """Candidates without the ones rejected in an earlier run for a reason that still applies. Returns (kept, skipped)."""
    from wrf.download import cache_key

    index = load_index(images_dir)
    if not index:
        return candidates, 0
    kept = [c for c in candidates if not (cache_key(c.image_url) in index and active(index[cache_key(c.image_url)][0], allow))]
    return kept, len(candidates) - len(kept)


def _used_paths(board: dict, extras: dict | None) -> set[str]:
    out: set[str] = set()
    for group in (board, extras or {}):
        for records in group.values():
            out |= {str(r.path) for r in records if r.path}
    return out


def finish_run(images_dir: Path, board: dict, extras: dict | None, rejected: dict[str, str], *, now: float | None = None) -> dict[str, int]:
    """Clean up after a run. `rejected` is {url hash: reason} collected during the run. Returns counts for the report."""
    now = time.time() if now is None else now
    used = _used_paths(board, extras)
    removed = freed = kept_used = 0
    if images_dir.is_dir():
        for f in images_dir.iterdir():
            if not f.is_file() or f.name == INDEX_NAME:
                continue
            try:
                if str(f) in used:
                    os.utime(f, (now, now))  # "last used" = now
                    kept_used += 1
                    continue
                size = f.stat().st_size
                f.unlink()
                removed += 1
                freed += size
            except OSError:
                pass
        # copies of used pictures from earlier runs: gone after 7 days without use
        for f in images_dir.iterdir():
            try:
                if f.is_file() and f.name != INDEX_NAME and now - f.stat().st_mtime > KEEP_USED_DAYS * 86400:
                    freed += f.stat().st_size
                    f.unlink()
                    removed += 1
            except OSError:
                pass
        index = load_index(images_dir)
        for key, reason in rejected.items():
            index[key] = [reason, int(now)]
        index = {k: v for k, v in index.items() if now - v[1] < KEEP_REJECTED_DAYS * 86400}
        if len(index) > MAX_INDEX:
            index = dict(sorted(index.items(), key=lambda kv: kv[1][1])[-MAX_INDEX:])
        try:
            (images_dir / INDEX_NAME).write_text(json.dumps(index), encoding="utf-8")
        except OSError:
            pass
    videos = images_dir.parent / "video"
    if videos.is_dir():  # downloaded videos are large and never needed again; their frames are pictures like the others
        shutil.rmtree(videos / "videos", ignore_errors=True)
        for f in (videos / "frames").glob("*") if (videos / "frames").is_dir() else []:
            try:
                if now - f.stat().st_mtime > KEEP_USED_DAYS * 86400:
                    f.unlink()
            except OSError:
                pass
    return {"removed": removed, "freed_bytes": freed, "kept": kept_used}


def enforce_limit(cache_root: Path, limit_bytes: int) -> int:
    """Trim the picture cache to `limit_bytes`: the least recently used files go first (the output folders hold copies of every picture used on a
    board). Returns the bytes freed. The rejected-pictures index and the learned-sites files are never touched."""
    files = []
    total = 0
    for sub in ("images", "video"):
        for f in (cache_root / sub).rglob("*") if (cache_root / sub).is_dir() else []:
            try:
                if f.is_file() and f.name != INDEX_NAME:
                    st = f.stat()
                    files.append((st.st_mtime, st.st_size, f))
                    total += st.st_size
            except OSError:
                pass
    freed = 0
    for _, size, f in sorted(files, key=lambda t: t[0]):
        if total - freed <= limit_bytes:
            break
        try:
            f.unlink()
            freed += size
        except OSError:
            pass
    return freed


def clear(cache_root: Path) -> float:
    """Empty the picture cache (pictures, rejected index, downloaded videos); returns the MB freed. Learned sites stay: they are what the app has learned."""
    before = size_mb(cache_root / "images") + size_mb(cache_root / "video")
    for sub in ("images", "video"):
        shutil.rmtree(cache_root / sub, ignore_errors=True)
    return before


def size_mb(root: Path) -> float:
    """Size of a cache folder in MB (0 when it does not exist)."""
    total = 0
    if root.is_dir():
        for dirpath, _, files in os.walk(root):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(dirpath, name))
                except OSError:
                    pass
    return total / (1024 * 1024)
