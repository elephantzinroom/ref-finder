"""The built-in search plus a SearXNG the user has set up and switched on in Advanced (0.27).

SearXNG is an extra engine next to the built-in ones: its results are merged with theirs (the built-in answers first, the same picture only once) and go through every filter
like any other result. If SearXNG stops answering during a run it is left out for the rest of the run and the finish block says so; the built-in search carries on alone."""

from __future__ import annotations

from wrf import config

import logging

from wrf.models import Candidate
from wrf.providers.searxng import SearXNGProvider, SearXNGUnavailable
from wrf.source_sites import SEARXNG_ONLY, SOCIAL

log = logging.getLogger(__name__)
FAILS_ALLOWED = config.COMBINED_FAILS_ALLOWED
KEY = "searxng"


class CombinedProvider:
    name = "builtin"  # the pipeline treats it as the built-in search (query count, pacing)
    has_searxng = True  # the plan may add the queries that only SearXNG answers

    def __init__(self, builtin, searx: SearXNGProvider):
        self._builtin, self._searx = builtin, searx
        self.query_delay = getattr(builtin, "query_delay", 0.0)
        self._fails = 0
        self._alive = True
        self._why = ""
        self._requests = 0
        self._results = 0

    def __getattr__(self, name):  # engines, max_pages ... come from the built-in search
        return getattr(self._builtin, name)

    def search(self, query: str, site: str | None = None, limit: int = 50, **kwargs) -> list[Candidate]:
        # (2026-11-16) a query for SearXNG alone (source_sites.toml [searxng]: sites that block programs, Instagram, X): the built-in search is not asked
        only = kwargs.get("engines") == SEARXNG_ONLY
        main = [] if only else self._builtin.search(query, site=site, limit=limit, **kwargs)
        if not self._alive:
            return main
        extra: list[Candidate] = []
        try:
            self._requests += 1
            # a social platform's name as a plain keyword finds anything ("x.com" brought cake recipes in a live test): its query uses "site:"
            if only and site in SOCIAL:
                query, site = f"{query} site:{site}", None
            extra = self._searx.search(query, site=site, limit=limit, language=kwargs.get("language"), pages=1 if only else 2)
            self._fails = 0
        except SearXNGUnavailable as exc:
            self._fails += 1
            self._why = str(exc)
            log.warning("SearXNG did not answer (%d): %s", self._fails, exc)
            if self._fails >= FAILS_ALLOWED:
                self._alive = False
        self._results += len(extra)
        seen = {c.image_url for c in main}
        merged = list(main)
        merged += [c for c in extra if c.image_url not in seen and not seen.add(c.image_url)]
        return merged

    def usable(self) -> bool:
        return bool(self._alive or self._builtin.usable())

    def health(self) -> dict[str, str]:
        out = dict(self._builtin.health())
        # (2026-11-16) "ok" said nothing about a SearXNG whose engines were suspended for the whole run (the FDP-9 run: Google, DuckDuckGo, Qwant, Yandex)
        out_of = getattr(self._searx, "suspended", lambda: [])()
        quiet = f"; engines that did not answer: {', '.join(out_of)}" if out_of else ""
        out[KEY] = (f"ok ({self._requests} requests, {self._results} results{quiet})" if self._alive
                    else f"skipped for this run: stopped answering{' (' + self._why + ')' if self._why else ''}")
        return out

    def close(self) -> None:
        self._searx.close()
        self._builtin.close()
