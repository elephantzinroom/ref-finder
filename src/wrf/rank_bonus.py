"""The extra rank score of a picture (a number added to its section score by sorter.sort_records): the exact variant typed, and everything that ranks a picture DOWN without
removing it. Pictures are only ever ranked down here; what is wrong is removed elsewhere.

  * the other AR-15 style (R10), the surplus of a page and of a site (R7 / R7b: a flood from one place goes after everything else),
  * a YouTube thumbnail with big coloured overlay letters (R7b),
  * imfdb.org (movie props) unless the search asks for a film (R7b),
  * a picture whose toy / render LOOK was over the limit but that was kept because nothing else says toy / render (0.20.6).
"""

from __future__ import annotations

from wrf import ar_style, config, title_card

FILM_WORDS = {"film", "films", "movie", "movies", "tv", "series", "show", "cinema", "episode", "season"}
PROP_SITES = ("imfdb.org",)


def asks_for_film(typed: str) -> bool:
    return bool(set(typed.casefold().replace("-", " ").split()) & FILM_WORDS)


def make(base, style: str | None, typed: str):
    """callable(record) -> rank score to add, on top of `base` (the variant bonus, or None)."""
    film = asks_for_film(typed)

    def bonus(r) -> float:
        s = r.scores
        out = base(r) if base else 0.0
        out += ar_style.penalty(r, style) + title_card.penalty(r)
        out -= config.PAGE_SURPLUS_PENALTY * (bool(s.page_surplus) + bool(s.site_surplus))
        if s.look_soft:  # looks like a toy / render but nothing else says so: kept, ranked lower (0.20.6)
            out -= config.LOOK_PENALTY
        if not film and any((r.candidate.domain or "").lower().removeprefix("www.").endswith(p) for p in PROP_SITES):
            out -= config.PROP_PENALTY
        return out

    return bonus
