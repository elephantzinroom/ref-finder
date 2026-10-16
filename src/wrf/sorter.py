"""Section assignment and in-section ranking (SPEC "Board sections", "Ranking inside sections").

An image goes into exactly one section, decided in this order:
close-up -> wear -> side -> orthos -> angles. Inside a section images are ranked by a
weighted score of the SPEC ranking rules, with the site score as a tie-leaning bonus.
"""

from __future__ import annotations

from wrf import config
from wrf.config import SiteList
from wrf.models import ImageRecord, Placement, Scores
from wrf.sites import candidate_is_mainstream, domain_score

SECTIONS = ("side", "orthos", "angles", "closeups", "wear")  # fixed board order

BLUR_HALF = 500.0  # blur value that counts as "half detail" (untuned)

# Weights per section; each row sums to 1. Terms are explained in rank_score().
# `size` (real pixels) carries 15-20%: big originals beat small ones, MIN_LONG_SIDE is the floor.
WEIGHTS: dict[str, dict[str, float]] = {
    # profile sections also reward `tidy`: a clean shot beats a gun lying on gear (SPEC "Background")
    # `flat` (1 - oblique) lifts true profiles; in `angles` the more oblique shot ranks higher
    "side": {"angle": 0.25, "whole": 0.10, "clean": 0.05, "tidy": 0.15, "flat": 0.10, "detail": 0.05, "gun": 0.05, "site": 0.10, "size": 0.15},
    "orthos": {"angle": 0.30, "whole": 0.15, "clean": 0.05, "tidy": 0.15, "detail": 0.05, "gun": 0.05, "site": 0.10, "size": 0.15},
    "angles": {"angle": 0.00, "whole": 0.20, "clean": 0.10, "detail": 0.15, "gun": 0.15, "oblique": 0.10, "site": 0.10, "size": 0.20},
    "closeups": {"angle": 0.00, "macro": 0.35, "worn": 0.10, "detail": 0.20, "gun": 0.05, "site": 0.10, "size": 0.20},
    "wear": {"angle": 0.00, "macro": 0.10, "worn": 0.35, "detail": 0.20, "gun": 0.05, "site": 0.10, "size": 0.20},
}


def side_prob(s: Scores) -> float:
    return s.angle.get("side", 0.0)


def ortho_prob(s: Scores) -> float:
    """Best single straight-on direction (not a sum, which let three weak guesses win)."""
    return max((s.angle.get(k, 0.0) for k in ("front", "rear", "top")), default=0.0)


def is_right_gun(s: Scores, minimum: float = config.RIGHT_GUN_MIN) -> bool:
    return s.right_gun >= minimum


def assign_section(s: Scores) -> str:
    """SPEC order: close-up, then worn whole gun, then side, then orthos, else angles."""
    if s.closeup >= config.CLOSEUP_MIN:
        return "closeups"
    if s.worn >= config.WORN_MIN:
        return "wear"
    side, ortho = side_prob(s), ortho_prob(s)
    three_q = s.angle.get("three_quarter", 0.0)
    if ortho >= config.ORTHO_MIN and ortho > side and ortho >= three_q:
        return "orthos"  # confident front/rear/top only
    if s.oblique >= config.OBLIQUE_MIN or (
        three_q >= config.THREE_QUARTER_MIN and three_q >= config.THREE_QUARTER_RATIO * side
    ):
        return "angles"  # clearly oblique or three-quarter: texturing / form reference
    if side >= config.STRAIGHT_MIN and side >= ortho and side >= three_q:
        return "side"  # strict: confident and not oblique
    return "angles"


def size_score(width: int, height: int, floor: int = config.MIN_LONG_SIDE) -> float:
    """0 at the MIN_LONG_SIDE floor, 1 at SIZE_FULL_SIDE and above (linear in between)."""
    span = max(1, config.SIZE_FULL_SIDE - floor)
    return min(1.0, max(0.0, (max(width, height) - floor) / span))


def rank_score(s: Scores, section: str, site: float, size: float = 0.5) -> float:
    """Weighted 0-1 score. Terms (all 0-1):
    angle  how straight-on the view is (side/ortho group probability)
    whole  whole gun in frame (1 - closeup)        macro  close/macro preferred
    clean  not worn (profile sections)             worn   worn preferred
    tidy   plain background, no clutter, hands or holster (1 - clutter, profile sections)
    detail sharpness (Laplacian, saturating)       gun    CLIP "right gun" confidence
    site   domain score from sites.py              size   real pixel size (size_score)
    """
    terms = {
        "angle": side_prob(s) if section == "side" else ortho_prob(s) if section == "orthos" else 0.0,
        "whole": 1.0 - s.closeup,
        "macro": s.closeup,
        "clean": 1.0 - s.worn,
        "tidy": 1.0 - s.clutter,
        "flat": 1.0 - s.oblique,
        "oblique": s.oblique,
        "worn": s.worn,
        "detail": s.blur / (s.blur + BLUR_HALF) if s.blur > 0 else 0.0,
        "gun": s.right_gun * (1.0 - s.fake),  # likely airsoft/toy looks rank down too
        "site": site,
        "size": size,
    }
    return sum(w * terms[name] for name, w in WEIGHTS[section].items())


def mainstream_allowance(others: int, mainstream: int, share: float = config.MAINSTREAM_SHARE) -> int:
    """How many mainstream images may stay so they are at most `share` of the final board.

    With `others` non-mainstream images on the board, m kept ones satisfy m <= share * (others + m),
    i.e. m <= others * share / (1 - share). At least one is always allowed, and when there is
    nothing else to show (others == 0) the cap is not applied: an all-mainstream board beats an
    empty one.
    """
    if mainstream <= 0:
        return 0
    if others <= 0:
        return mainstream
    return min(mainstream, max(1, int(others * share / (1.0 - share))))


def select_board(
    board: dict[str, list[ImageRecord]], size: int | None
) -> tuple[dict[str, list[ImageRecord]], dict[str, list[ImageRecord]]]:
    """Keep at most `size` images on the board; the rest become the `extra` set.

    Taken round-robin by rank over the sections (every section's best first), so a big section
    cannot starve a small one. Both parts stay ranked inside their section; `size` of None or 0
    keeps everything. Extras keep their section and are re-ranked 1.. among themselves.
    """
    total = sum(len(v) for v in board.values())
    empty = {name: [] for name in SECTIONS}
    if not size or size <= 0 or total <= size:
        return board, empty
    keep = {name: 0 for name in SECTIONS}
    taken, rank = 0, 0
    while taken < size:
        progressed = False
        for name in SECTIONS:
            if taken < size and len(board.get(name, [])) > rank:
                keep[name] += 1
                taken += 1
                progressed = True
        if not progressed:
            break
        rank += 1
    kept = {name: board.get(name, [])[: keep[name]] for name in SECTIONS}
    extra = {name: board.get(name, [])[keep[name]:] for name in SECTIONS}
    for name in SECTIONS:
        for rank_, rec in enumerate(extra[name], start=1):
            rec.placement = Placement(section=name, rank=rank_, score=rec.placement.score)
    return kept, extra


def sort_records(
    records: list[ImageRecord],
    sites: SiteList,
    learned: dict[str, float] | None = None,
    dropped: list[ImageRecord] | None = None,
) -> dict[str, list[ImageRecord]]:
    """Drop wrong-gun images, assign sections, rank, and set `placement` on every kept record.

    Returns {section: ranked records} with all five sections present (maybe empty), in
    SPEC order. Ties keep input order. The mainstream group is capped at MAINSTREAM_SHARE of
    the board: the lowest-scoring mainstream images are removed and, if `dropped` is given,
    appended to it.
    """
    out: dict[str, list[tuple[float, int, ImageRecord]]] = {name: [] for name in SECTIONS}
    for i, rec in enumerate(records):
        if not is_right_gun(rec.scores):
            rec.placement = None
            continue
        section = assign_section(rec.scores)
        site = domain_score(rec.candidate.domain, sites, learned)
        size = size_score(rec.width, rec.height) if rec.width and rec.height else 0.5
        out[section].append((rank_score(rec.scores, section, site, size), i, rec))

    main = [
        (score, i, rec, name)
        for name, items in out.items()
        for score, i, rec in items
        if candidate_is_mainstream(rec.candidate, sites)
    ]
    others = sum(len(items) for items in out.values()) - len(main)
    keep = mainstream_allowance(others, len(main))
    if keep < len(main):
        main.sort(key=lambda t: (-t[0], t[1]))
        for score, i, rec, name in main[keep:]:
            out[name] = [t for t in out[name] if t[2] is not rec]
            rec.placement = None
            if dropped is not None:
                dropped.append(rec)

    board: dict[str, list[ImageRecord]] = {}
    for name in SECTIONS:
        ranked = sorted(out[name], key=lambda t: (-t[0], t[1]))
        for rank, (score, _, rec) in enumerate(ranked, start=1):
            rec.placement = Placement(section=name, rank=rank, score=round(score, 4))
        board[name] = [rec for _, _, rec in ranked]
    return board
