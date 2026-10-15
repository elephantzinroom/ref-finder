"""The interface every search provider implements."""

from __future__ import annotations

from typing import Protocol

from wrf.models import Candidate


class Provider(Protocol):
    name: str

    def search(self, query: str, site: str | None = None, limit: int = 50) -> list[Candidate]:
        """Return image candidates for `query`, optionally restricted to one domain."""
        ...
