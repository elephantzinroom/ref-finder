"""What the command line and the window both do before a run (cleanup step B7): which search provider, the user's own SearXNG beside it, the run's options,
and the percent a progress message stands for. No Qt and no pipeline import here, so both sides (and the worker process) can use it.

The two sides differ on purpose in two places, kept exactly as they were:
  * patents: the window switches the patent drawings on for the search modes "Photos + patents" and "Patents only"; the command line only with --patents-only
    (or when `patents` is among the filters named with --allow);
  * "PDF link only": the window passes it on from Preferences; the command line has no such switch and always saves the PDFs.
"""

from __future__ import annotations

# Progress messages from pipeline.run -> percent complete (prefix match, in run order).
STAGES = (
    ("searching", 5),
    ("downloading", 20),
    ("checking", 55),
    ("looking", 60),
    ("removing", 65),
    ("classifying", 70),
    ("sorting", 90),
    ("writing", 95),
)


def stage_percent(message: str) -> int | None:
    """Map a pipeline progress message to 0-100, or None if it is not a known stage."""
    for prefix, percent in STAGES:
        if message.startswith(prefix):
            return percent
    return None


def make_provider(name: str):
    """Return (provider, score_fn). score_fn None means the real CLIP classifier."""
    if name == "fixtures":
        from wrf.providers.fixtures import FixturesProvider, fixture_scorer

        return FixturesProvider(), fixture_scorer()
    if name == "builtin":
        from wrf.providers.builtin import BuiltinProvider

        return BuiltinProvider(), None
    if name == "searxng":
        from wrf.providers.searxng import SearXNGProvider

        return SearXNGProvider(), None
    raise ValueError(f"unknown provider {name!r}")


def with_own_searxng(provider, provider_name: str, prefs):
    """(0.27, Advanced) The user's own SearXNG as an extra engine next to the built-in search, when Preferences say so; the built-in search carries on alone if it
    stops answering. Any other provider is returned as it is."""
    if provider_name == "builtin" and prefs.searxng_on:
        from wrf.providers.combined import CombinedProvider
        from wrf.providers.searxng import SearXNGProvider

        return CombinedProvider(provider, SearXNGProvider(base_url=prefs.searxng_url))
    return provider


def run_options(board_size, allow, deep, debug, *, with_patents: bool = False, patents_only: bool = False, pdf_link: bool = False, **extra) -> dict:
    """The options of pipeline.run for one search. `allow`: the filters switched off; `with_patents` adds the patent drawings, `pdf_link` "PDF link only" (both are
    entries of the same list). `extra`: options only one side has (the command line's --max and --page)."""
    allow = list(allow)
    if with_patents and "patents" not in allow:
        allow.append("patents")
    if pdf_link and "pdf_link" not in allow:
        allow.append("pdf_link")
    return dict(**extra, board_size=board_size, allow=allow, deep=deep, debug=debug, patents_only=patents_only)
