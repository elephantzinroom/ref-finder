"""Which pictures were being decoded when a worker process died (0.21.2).

A native crash (an access violation inside a picture library) cannot be caught by the program. Before every decode the picture's cache file is noted here - one slot per thread, so
pictures decoded in parallel are all noted - and the note is on disk. The SUPERVISOR (supervised.py), which watches the worker process, reads the note after a death that is a confirmed
native crash (an abnormal exit code AND an entry of the worker's crash trace file) and counts one crash against every picture that was in flight. A picture becomes "poisoned" - never
fetched or decoded again - only when it was in flight at TWO crashes, and an entry expires after 30 days. Nothing else poisons a picture: Stop, closing the app, the PC going to sleep or a
power cut leave a note that is only ever deleted. The poison list is written into every run's debug log.

    breadcrumb.start(cache_dir)     opens the note of this run (a stale note of an earlier run is removed, never counted) and loads the poison list
    breadcrumb.mark(path)           before a decode      breadcrumb.clear()   between stages      breadcrumb.finish()   at the normal end
    breadcrumb.inflight(cache_dir)  the pictures noted by a (dead) worker      breadcrumb.record_crash(cache_dir, items)      the supervisor's count
    breadcrumb.is_poisoned(url)     the download step skips such addresses     breadcrumb.describe()   the list, for the debug log"""

from __future__ import annotations

from wrf import config

import hashlib
import json
import threading
import time
from pathlib import Path

NL = chr(10)
POISON_AFTER = config.BREADCRUMB_POISON_AFTER
EXPIRE_DAYS = config.BREADCRUMB_EXPIRE_DAYS
NOTE_NAME, POISON_NAME, TRACE_NAME, CRASH_NOTE_NAME = "inflight.json", "poison.json", "crash_trace.txt", "last_crash.txt"

_NOTE: Path | None = None
_POISON: dict[str, dict] = {}
_SLOTS: dict[int, str] = {}
_LOCK = threading.Lock()


def trace_file(cache_dir) -> Path:
    return Path(cache_dir) / TRACE_NAME


def _load_poison(cache_dir) -> dict[str, dict]:
    try:
        data = json.loads((Path(cache_dir) / POISON_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    cutoff = time.time() - EXPIRE_DAYS * 86400
    # (entries older than 30 days are forgotten)
    return {k: v for k, v in data.items() if isinstance(v, dict) and v.get("last", 0) >= cutoff}


def start(cache_dir) -> None:
    """Open this run's note and load the poison list. A note left by an earlier run is just removed: it proves nothing."""
    global _NOTE, _POISON
    with _LOCK:
        _SLOTS.clear()
        _NOTE, _POISON = None, {}
        if cache_dir is None:
            return
        try:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            _NOTE = Path(cache_dir) / NOTE_NAME
            _POISON = _load_poison(cache_dir)
            _NOTE.write_text("[]", encoding="utf-8")
        except OSError:
            _NOTE = None


def _write() -> None:
    if _NOTE is not None:
        try:
            _NOTE.write_text(json.dumps(sorted(set(_SLOTS.values()))), encoding="utf-8")
        except OSError:
            pass


def mark(path) -> None:
    """The picture this thread is about to decode (never raises)."""
    if _NOTE is not None:
        with _LOCK:
            _SLOTS[threading.get_ident()] = str(path)
            _write()


def clear() -> None:
    """Nothing is being decoded (a stage ended)."""
    if _NOTE is not None:
        with _LOCK:
            _SLOTS.clear()
            _write()


def finish() -> None:
    global _NOTE
    with _LOCK:
        _SLOTS.clear()
        if _NOTE is not None:
            try:
                _NOTE.unlink(missing_ok=True)
            except OSError:
                pass
        _NOTE = None


def inflight(cache_dir) -> list[str]:
    """The pictures the worker had noted when it died (the file names of its cache)."""
    try:
        return [str(x) for x in json.loads((Path(cache_dir) / NOTE_NAME).read_text(encoding="utf-8"))]
    except (OSError, ValueError):
        return []


def record_crash(cache_dir, items: list[str]) -> dict[str, int]:
    """Count one CONFIRMED native crash against every picture that was in flight. Returns {file stem: crashes so far}."""
    poison = _load_poison(cache_dir)
    now = time.time()
    for item in items:
        stem = Path(item).stem
        e = poison.setdefault(stem, {"crashes": 0, "first": now, "last": now})
        e["crashes"] += 1
        e["last"] = now
    try:
        (Path(cache_dir) / POISON_NAME).write_text(json.dumps(poison, indent=1), encoding="utf-8")
    except OSError:
        pass
    return {Path(i).stem: poison[Path(i).stem]["crashes"] for i in items}


def is_poisoned(url: str) -> bool:
    return bool(_POISON) and _POISON.get(hashlib.sha1(url.encode("utf-8")).hexdigest(), {}).get("crashes", 0) >= POISON_AFTER


def reload(cache_dir) -> None:
    """The supervisor counted a crash: the poison list of this process is read again (a restarted run in the same process)."""
    global _POISON
    _POISON = _load_poison(cache_dir) if cache_dir is not None else {}


def describe() -> str:
    """One line per entry for the debug log: the picture's cache file, how many crashes it was in flight at, and whether it is skipped."""
    if not _POISON:
        return "poison list: empty"
    lines = [f"  {stem}: in flight at {e['crashes']} crash(es), {'SKIPPED' if e['crashes'] >= POISON_AFTER else 'counted only'}, last {time.strftime('%Y-%m-%d', time.localtime(e['last']))}" for stem, e in sorted(_POISON.items())]
    return "poison list (a picture is skipped after 2 confirmed crashes; entries expire after 30 days):\n" + "\n".join(lines)


def save_crash_note(cache_dir, exitcode) -> None:
    """After a CONFIRMED crash: the crash trace (where the program was), the exit code and the pictures that were being decoded, kept in one file (the next crash replaces it;
    the trace file itself is emptied when the next worker starts). "Save debug files" adds it to the zip."""
    try:
        trace = trace_file(cache_dir).read_text(encoding="utf-8", errors="replace")
    except OSError:
        trace = ""
    lines = [f"crash at {time.strftime('%Y-%m-%d %H:%M:%S')}, exit code {exitcode} (0x{(exitcode or 0) & 0xFFFFFFFF:08X})", "pictures being decoded (their cache files):"]
    lines += [f"  {x}" for x in inflight(cache_dir)] or ["  (none noted)"]
    lines += ["", "crash trace:", trace.strip() or "(empty)"]
    try:
        (Path(cache_dir) / CRASH_NOTE_NAME).write_text(NL.join(lines) + NL, encoding="utf-8")
    except OSError:
        pass


def bundle_files(cache_dir) -> dict[str, str]:
    """{name: text} for the debug zip: the last crash note and the poison list as lines (no pictures, no addresses)."""
    out: dict[str, str] = {}
    try:
        out[CRASH_NOTE_NAME] = (Path(cache_dir) / CRASH_NOTE_NAME).read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    poison = _load_poison(cache_dir)
    if poison:
        out["picture_poison_list.txt"] = NL.join(f"{k}: in flight at {v.get('crashes')} confirmed crash(es), last {time.strftime('%Y-%m-%d', time.localtime(v.get('last', 0)))}" for k, v in sorted(poison.items())) + NL
    return out
