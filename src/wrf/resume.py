"""A restarted worker CONTINUES instead of searching again (0.21.2): the answers of every search query are kept in a small file of the picture cache while the first worker runs, and a
restarted worker is given the same file, so its queries are answered from it at once (no network, no pause between queries). The downloads are in the picture cache already.
The file belongs to one run (a run id made by the supervisor) and is deleted when the run ends."""

from __future__ import annotations

import dataclasses
import inspect
import json
import threading
from pathlib import Path

from wrf.models import Candidate


class ResumeProvider:
    """Wraps a search provider: answers a query it has seen in this run from the file, asks the provider otherwise and remembers the answer."""

    def __init__(self, provider, path: Path):
        self._provider, self._path = provider, Path(path)
        self._lock = threading.Lock()
        try:
            self._seen: dict = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._seen = {}
        self.replayed = 0
        if self._seen:
            self.query_delay = 0.0  # answered from the file: no pause between queries

    def __getattr__(self, name):  # name, health(), usable(), engines ... come from the real provider
        return getattr(self._provider, name)

    def search(self, query, site=None, limit=50, **kwargs):
        key = json.dumps([query, site, limit, sorted((k, v) for k, v in kwargs.items() if v is not None)], ensure_ascii=False, default=str)
        with self._lock:
            hit = self._seen.get(key)
        if hit is not None:
            self.replayed += 1
            return [Candidate(**d) for d in hit]
        try:
            params = inspect.signature(self._provider.search).parameters
            takes_any = any(p.kind is p.VAR_KEYWORD for p in params.values())
            kwargs = {k: v for k, v in kwargs.items() if takes_any or k in params}  # (only what the real provider's search takes: gather passes hints to every provider that seems to take them)
            if takes_any or "limit" in params:
                kwargs["limit"] = limit
        except (TypeError, ValueError):
            pass
        found = self._provider.search(query, site=site, **kwargs)
        with self._lock:
            self._seen[key] = [dataclasses.asdict(c) for c in found]
            try:
                self._path.write_text(json.dumps(self._seen, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return found


def file_for(cache_dir, run_id: str) -> Path:
    return Path(cache_dir) / f"resume_{run_id}.json"
