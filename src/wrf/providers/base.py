"""The interface every search provider implements."""

from __future__ import annotations

from typing import Protocol

from wrf.models import Candidate


class Provider(Protocol):
    name: str

    def search(
        self,
        query: str,
        site: str | None = None,
        limit: int = 50,
        *,
        engines: str | None = None,
        language: str | None = None,
    ) -> list[Candidate]:
        """Return image candidates for `query`, optionally restricted to one domain.

        `engines` / `language` are per-query hints from the regional planner; a provider that
        cannot use them (the offline fixtures) simply ignores them.
        """
        ...
