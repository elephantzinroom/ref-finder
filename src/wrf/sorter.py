"""Section assignment and in-section ranking (SPEC "Board sections", "Ranking inside sections").

An image goes into exactly one section, decided in this order:
close-up -> wear -> side -> orthos -> angles. Inside a section images are ranked by a
weighted score of the SPEC ranking rules, with the site score as a tie-leaning bonus.
"""

from __future__ import annotations

from wrf import config
from wrf.config import SiteList
from wrf.models import ImageRecord, Placement, Scores
from wrf import accessories, attach_orient, attachments, credits, magazines, orientation
from wrf import sites as sites_mod
from wrf.sites import candidate_is_mainstream, domain_score

# fixed board order; accessories only with the filter off; top / ends / mounts / markings / mounted belong to attachment boards, attachments
# to gun boards (D4)
SECTIONS = ("side", "top", "ends", "orthos", "angles", "mounts", "markings", "disassembled", "magazines", "closeups", "wear", "mounted", "diagrams", "patents", "attachments", "accessories")

BLUR_HALF = config.SORTER_BLUR_HALF

# Weights per section; each row sums to 1. Terms are explained in rank_score().
# `size` (real pixels) carries 15-20%: big originals beat small ones, MIN_LONG_SIDE is the floor.
WEIGHTS: dict[str, dict[str, float]] = {
    # profile sections also reward `tidy`: a clean shot beats a gun lying on gear (SPEC "Background")
    # `flat` (1 - oblique) lifts true profiles; in `angles` the more oblique shot ranks higher
    "side": {"angle": 0.25, "whole": 0.10, "clean": 0.05, "tidy": 0.15, "flat": 0.10, "detail": 0.05, "gun": 0.05, "site": 0.10, "size": 0.15},
    "orthos": {"angle": 0.30, "whole": 0.15, "clean": 0.05, "tidy": 0.15, "detail": 0.05, "gun": 0.05, "site": 0.10, "size": 0.15},
    "angles": {"angle": 0.00, "whole": 0.20, "clean": 0.10, "detail": 0.15, "gun": 0.15, "oblique": 0.10, "site": 0.10, "size": 0.20},
    "closeups": {"angle": 0.00, "macro": 0.35, "worn": 0.10, "detail": 0.20, "gun": 0.05, "site": 0.10, "size": 0.20},
    "disassembled": {"angle": 0.00, "detail": 0.30, "gun": 0.20, "disassembled": 0.20, "site": 0.10, "size": 0.20},
    "magazines": {"detail": 0.30, "site": 0.20, "size": 0.50},  # R39: the CLIP gun score means nothing for a magazine on its own
    "diagrams": {"site": 0.2, "size": 0.8},
    # drawing sheets of patents (E3): kept in the order of the index, see sort_records  # drawing pages of PDFs: no photo scores apply
    "patents": {"site": 0.2, "size": 0.8},
    "accessories": {"site": 0.2, "size": 0.8},  # nothing to rank by: the biggest, best-sourced first
    "wear": {"angle": 0.00, "macro": 0.10, "worn": 0.35, "detail": 0.20, "gun": 0.05, "site": 0.10, "size": 0.20},
    # attachment boards / the Attachments section (D4): the CLIP gun score means nothing for an attachment, so it carries no weight here
    "top": {"detail": 0.30, "site": 0.20, "size": 0.50}, "ends": {"detail": 0.30, "site": 0.20, "size": 0.50}, "mounts": {"detail": 0.30, "site": 0.20, "size": 0.50},
    "markings": {"macro": 0.30, "detail": 0.30, "site": 0.10, "size": 0.30}, "mounted": {"detail": 0.30, "site": 0.20, "size": 0.50},
    "attachments": {"detail": 0.30, "site": 0.20, "size": 0.50},
}


def side_prob(s: Scores) -> float:
    return s.angle.get("side", 0.0)


def ortho_prob(s: Scores) -> float:
    """Best single straight-on direction (not a sum, which let three weak guesses win)."""
    return max((s.angle.get(k, 0.0) for k in ("front", "rear", "top")), default=0.0)


def is_right_gun(s: Scores, minimum: float = config.RIGHT_GUN_MIN) -> bool:
    return s.right_gun >= minimum


def right_gun_min_for(board_size: int | None) -> float:
    """The right-gun threshold grows with the board (R7): a Max board let in a Barrett M82, a Boys AT rifle and bare lowers on an AR-15 search.
    60 pictures or fewer: RIGHT_GUN_MIN; Max (0) and 1000+: +0.25; in between linear."""
    n = 60 if board_size is None else (1000 if board_size <= 0 else board_size)
    return config.RIGHT_GUN_MIN + 0.25 * min(1.0, max(0.0, (n - 60) / 400.0))


def is_thumbnail(rec: ImageRecord) -> bool:
    from wrf.games import THUMBNAIL_HOSTS

    host = (rec.candidate.domain or "").lower()
    return any(host == d or host.endswith("." + d) for d in THUMBNAIL_HOSTS)


def condition_label(s: Scores, asked: tuple[str, ...] = ()) -> str:
    """The wear condition a picture shows: the best of the ASKED conditions when one reaches CONDITION_MIN (so "rust" is not lost to a
    stronger "dirty" score), else the best of all; 'other' when none does."""
    if s.condition:
        best = max((c for c in asked if c in s.condition), key=lambda c: s.condition[c], default=None)
        if best is not None and s.condition[best] >= config.CONDITION_MIN:
            return best
        key, p = max(s.condition.items(), key=lambda kv: kv[1])
        if p >= config.CONDITION_MIN:
            return key
    return "other"


def assign_section(s: Scores, asked: tuple[str, ...] = (), tube: bool = False) -> str:
    """SPEC order: disassembled (a field strip is not a close-up), close-up, worn whole gun, side, orthos, else angles.
    In a condition search (`asked`), a picture that shows any wear condition clearly goes to `wear` first."""
    return decide(s, asked, tube)[0]


def decide(s: Scores, asked: tuple[str, ...] = (), tube: bool = False) -> tuple[str, str]:
    """(section, the rule that decided it, in words with the numbers): the debug report prints the rule."""
    section, why = _decide(s, asked, tube)
    # (0.20.6) the title names a part or accessory: the picture shows that part
    if s.part_named and section in ("side", "orthos", "angles"):
        return "closeups", f"a part or accessory is named in the title (was {section}: {why})"
    return section, why


def _decide(s: Scores, asked: tuple[str, ...] = (), tube: bool = False) -> tuple[str, str]:
    if s.drawing >= config.DRAWING_MIN:
        # drawings and scanned book pages: never wear, never a close-up
        return "diagrams", f"drawing {s.drawing:.2f} >= {config.DRAWING_MIN}"
    if s.accessory_forced or (s.accessory >= config.ACCESSORY_MIN and not accessories.whole_gun(s)):
        # only reaches the board when the accessories filter is off
        return "accessories", f"accessory {s.accessory:.2f} >= {config.ACCESSORY_MIN} and ahead of the gun score {s.right_gun:.2f} by {config.ACCESSORY_MARGIN}"
    if asked and condition_label(s, asked) != "other":
        return "wear", f"asked condition {condition_label(s, asked)}"
    # people are the main subject (soldiers in a doorway): never "taken apart" (0.24.2: a Commons photo of the FAMAS in use went to
    # Disassembled)
    action = s.main_person >= config.ORTHO_PERSON_MAX
    if s.disassembled >= config.DISASSEMBLED_MIN and not action:
        return "disassembled", f"disassembled {s.disassembled:.2f} >= {config.DISASSEMBLED_MIN}"
    # (the whole gun in the frame is never a close-up: it goes on to Side profiles / Other angles)
    if s.closeup >= config.CLOSEUP_MIN and s.whole_gun < config.WHOLE_GUN_MIN:
        return "closeups", f"closeup {s.closeup:.2f} >= {config.CLOSEUP_MIN}, not a whole gun ({s.whole_gun:.2f} < {config.WHOLE_GUN_MIN})"
    # a field-stripped gun, a loose frame / receiver, parts laid out: never Side profiles (0.20.5; after the close-up rule: a detail shot
    # stays a close-up)
    if s.taken_apart >= config.TAKEN_APART_MIN and not action:
        return "disassembled", f"taken apart or frame only {s.taken_apart:.2f} >= {config.TAKEN_APART_MIN}"
    if s.worn >= config.WORN_MIN and s.closeup >= config.WEAR_CLOSEUP_MIN:
        return "wear", f"worn {s.worn:.2f} >= {config.WORN_MIN}"
    side, ortho = side_prob(s), ortho_prob(s)
    three_q = s.angle.get("three_quarter", 0.0)
    ortho_min = config.ORTHO_TUBE_MIN if tube else config.ORTHO_MIN  # (R6: a long round tube reads as a front view)
    # (a soldier firing the gun is not a front view of it)
    if ortho >= ortho_min and ortho > side and ortho >= three_q and s.main_person < config.ORTHO_PERSON_MAX:
        return "orthos", f"front/rear/top {ortho:.2f} >= {ortho_min} and above side {side:.2f}"  # confident front/rear/top only
    if s.oblique >= config.OBLIQUE_MIN:
        return "angles", f"oblique {s.oblique:.2f} >= {config.OBLIQUE_MIN}"
    # (0.21.1) the retrained side model, not the old three-quarter prompts, decides Side against Other angles
    if s.side_read and abs(s.side_score) >= config.SIDE_MODEL_SURE:
        # clearly oblique or three-quarter: texturing / form reference
        return "side", f"side model reads a profile ({s.side_score:+.2f}, needs {config.SIDE_MODEL_SURE:.2f}), not oblique ({s.oblique:.2f})"
    if three_q >= config.THREE_QUARTER_MIN and three_q >= config.THREE_QUARTER_RATIO * side:
        return "angles", f"three-quarter {three_q:.2f} >= {config.THREE_QUARTER_MIN} and {config.THREE_QUARTER_RATIO} x side {side:.2f}"
    if side >= config.STRAIGHT_MIN and side >= ortho and side >= three_q:
        return "side", f"side {side:.2f} >= {config.STRAIGHT_MIN}, not oblique ({s.oblique:.2f})"  # strict: confident and not oblique
    return "angles", f"no view clearly decided (side {side:.2f}, front/rear/top {ortho:.2f}, three-quarter {three_q:.2f})"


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
        "disassembled": s.disassembled,
        "detail": s.blur / (s.blur + BLUR_HALF) if s.blur > 0 else 0.0,
        "gun": s.right_gun * (1.0 - s.fake),  # likely airsoft/toy looks rank down too
        "site": site,
        "size": size,
    }
    return sum(w * terms[name] for name, w in WEIGHTS[section].items())


def select_board(
    board: dict[str, list[ImageRecord]], size: int | None
) -> tuple[dict[str, list[ImageRecord]], dict[str, list[ImageRecord]]]:
    """Keep at most `size` images on the board; the rest become the `extra` set.

    Taken round-robin by rank over the sections (every section's best first), so a big section
    cannot starve a small one. Both parts stay ranked inside their section; `size` of None or 0
    keeps everything. Extras keep their section and are re-ranked 1.. among themselves.
    """
    # (0.28) the per-site cap on EVERY board size: what a site has over its share goes to the extra folder
    surplus = {name: [r for r in board.get(name, []) if r.scores.site_surplus] for name in SECTIONS}
    if not any(surplus.values()):
        return _select(board, size)
    board = {name: [r for r in recs if not r.scores.site_surplus] if name in surplus else recs for name, recs in board.items()}
    kept, extra = _select(board, size)
    for name in SECTIONS:
        if surplus.get(name):
            extra[name] = list(extra.get(name, [])) + surplus[name]
            for rank_, rec in enumerate(extra[name], start=1):
                rec.placement = Placement(section=name, rank=rank_, score=rec.placement.score)
    return kept, extra


def select_board_tiered(board: dict, size: int | None, first) -> tuple[dict, dict]:
    """(0.28.7) A version was typed (CZ 75 Compact): the board is filled in TIERS, no rank bonus. Tier 1: every picture whose text names the version (`first(record)` true) fills the slots,
    best first; tier 2: the parent-only pictures ("CZ 75") only take the slots that are left. What does not fit goes to the extra folder."""
    named = {n: [r for r in recs if first(r)] for n, recs in board.items()}
    rest = {n: [r for r in recs if not first(r)] for n, recs in board.items()}
    kept1, extra1 = select_board(named, size)
    left = None if not size or size <= 0 else max(0, size - sum(len(v) for v in kept1.values()))
    if left == 0:
        kept2, extra2 = {n: [] for n in SECTIONS}, {n: list(rest.get(n, [])) for n in SECTIONS}
    else:
        kept2, extra2 = select_board(rest, left)
    kept = {n: list(kept1.get(n, [])) + list(kept2.get(n, [])) for n in SECTIONS}
    extra = {n: list(extra1.get(n, [])) + list(extra2.get(n, [])) for n in SECTIONS}
    for n in SECTIONS:
        for rank_, rec in enumerate(kept[n], start=1):
            if rec.placement is not None:
                rec.placement = Placement(section=n, rank=rank_, score=rec.placement.score)
        for rank_, rec in enumerate(extra[n], start=1):
            if rec.placement is not None:
                rec.placement = Placement(section=n, rank=rank_, score=rec.placement.score)
    return kept, extra


def _select(
    board: dict[str, list[ImageRecord]], size: int | None
) -> tuple[dict[str, list[ImageRecord]], dict[str, list[ImageRecord]]]:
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


def orient_side(entries: list, left_hand: bool, attachment: bool = False) -> bool:
    """Read the orientation of every Side picture (orientation.py; an attachment board: attach_orient.py, riflescopes and lights only). True when at least
    one is decided (left / right / left-hand model): only then the Side section is grouped and labelled; otherwise it stays exactly as before."""
    if not attachment:
        # gun boards: the side rows are read after the board is cut (pipeline_end.orient_board, R6): only the pictures that stay are looked
        # at
        return False
    decided = False
    for t in entries:
        rec = t[4]
        res = attach_orient.label_for(rec)
        s = rec.scores
        s.orient, s.orient_thick, s.orient_grip, s.orient_conf, s.orient_why = res.label, res.thick, res.grip, res.confidence, res.why
        decided = decided or res.label != "other"
    if not decided:
        for t in entries:
            t[4].scores.orient = ""
    return decided


def read_sides(records: list[ImageRecord], asked: tuple[str, ...], tube: bool, right_gun_min: float) -> int:
    """The side model's score of every picture that would otherwise go to Other angles (one CLIP pass over the halves of those pictures); returns how many were read.
    A picture it reads clearly as a profile is placed in Side by `_decide`. Pictures without a file (test doubles, fixtures) are left alone."""
    from pathlib import Path

    from wrf import orientation

    need = [r for r in records if not r.scores.side_read and r.path is not None and r.candidate.source not in ("pdf-diagram", "patent")
            and is_right_gun(r.scores, right_gun_min) and assign_section(r.scores, asked, tube) == "angles" and Path(r.path).is_file()]
    if not need:
        return 0
    for rec, score in zip(need, orientation.scores_for([Path(r.path) for r in need])):
        rec.scores.side_score, rec.scores.side_read = score, True
    return len(need)


def sort_records(
    records: list[ImageRecord],
    sites: SiteList,
    learned: dict[str, float] | None = None,
    asked: tuple[str, ...] = (),
    left_hand: bool = False,  # the search itself asked for a left-hand model
    # the search is an attachment (PSO-1): only pictures that name it are placed, in the attachment sections
    attachments_board: bool = False,
    named=None,  # callable(record) -> bool: the gun's name in the page's own title / address; Accessories and Wear pictures need it (R7)
    right_gun_min: float = config.RIGHT_GUN_MIN,  # grows with the board size (right_gun_min_for)
    tube: bool = False,  # a tube weapon (RPG-7, Carl Gustaf): front / rear / top needs a much surer score
    # callable(record) -> extra rank score: pictures that name the exact variant (SR-3M) above ones that only name the base gun
    name_bonus=None,
    # a launcher board: the Magazines section takes only pictures whose text names the ammunition (a whole tube is the launcher, not its
    # "magazine")
    ammo_strict: bool = False,
    # launchers (launchers.py): callable(record) -> bool: the page names the launcher's AMMUNITION; counts as the name for the Magazines
    # section only
    ammo_named=None,
    # unknown gun name: callable(record) -> does its text name the gun? Pictures without it are not placed
    name_evidence=None,
) -> dict[str, list[ImageRecord]]:
    """Drop wrong-gun images, assign sections, rank, and set `placement` on every kept record.

    Returns {section: ranked records} with all five sections present (maybe empty), in
    SPEC order. Ties keep input order. Mainstream-group images (Pinterest ...) are never removed
    but rank below every other site's image in every section, whatever their scores; blurry
    images (only present when that filter is off) rank below all sharp ones.
    """
    out: dict[str, list[tuple[bool, bool, float, int, ImageRecord]]] = {name: [] for name in SECTIONS}
    if not attachments_board:
        read_sides(records, asked, tube, right_gun_min)
    for i, rec in enumerate(records):
        if rec.candidate.source == "pdf-diagram":  # drawings from manuals: their own section, no gun check
            # R2: on an attachment board a manual page needs the attachment's name in its source too
            if attachments_board and not attachments.exempt(rec):
                rec.placement = None
                continue
            section = "diagrams"
        elif rec.candidate.source == "patent":  # drawing sheets of patents (E3): their own section, never mixed into Diagrams, no gun check
            section = "patents"
        elif attachments_board and not attachments.exempt(rec):
            rec.placement = None  # an attachment board places only the pictures whose text names the attachment
            continue
        elif attachments_board:
            section = attachments.assign_section(rec.scores)[0]
        elif attachments.exempt(rec) and rec.scores.attach_mounted < config.ATTACH_MOUNTED_MIN:
            section = "attachments"  # an attachment of this gun on its own: not judged as the gun
        elif attachments.exempt(rec):
            section = assign_section(rec.scores, asked, tube)  # mounted on the gun: a gun picture, named by its text
        elif named is not None and not magazines.SUPPRESS and not ammo_strict and not attachments_board and magazines.title_hit(rec.candidate) and named(rec) and (magazines.KIND == "revolver" or (rec.scores.magazine >= config.MAGAZINE_MIN and rec.scores.whole_gun < config.WHOLE_GUN_MIN)):
            # (0.28) a listing titled "магазин для ТТ" / "TT-33 magazine" is a magazine, whatever CLIP made of the picture
            section = "magazines"
        elif named is not None and not magazines.SUPPRESS and magazines.KIND != "revolver" and rec.scores.magazine >= config.MAGAZINE_MIN and rec.scores.whole_gun < config.WHOLE_GUN_MIN and ((ammo_named is not None and ammo_named(rec)) if ammo_strict else (named(rec) or (ammo_named is not None and ammo_named(rec)))):
            section = "magazines"  # R39: a magazine of this gun (its page names the gun): not judged as "the gun"
        # (a WHOLE gun with its drum in the frame is a gun picture, not a magazine: 0.20.6)
        elif not magazines.SUPPRESS and magazines.KIND != "revolver" and rec.scores.magazine >= config.MAGAZINE_MIN and rec.scores.whole_gun < config.WHOLE_GUN_MIN and not attachments_board and not ammo_strict:
            rec.placement = None  # a magazine whose page does not name the gun: never padded in as another section
            continue
        # (2026-11-17, the user's Magpul FDP-9 run) no way in on the gun score alone: the maker's word in the gun's name makes CLIP
        # score every Magpul sight, stock and magazine above 0.97 (10 of 25 board pictures). Pictures that LOOK like the named ones
        # are already in name_evidence (reference_match.extend)
        elif name_evidence is not None and not name_evidence(rec):
            rec.placement = None
            continue
        # a rare gun: CLIP does not know it, so a picture whose title names it is trusted (the gate and type checks already ran)
        elif not is_right_gun(rec.scores, right_gun_min) and not (name_evidence is not None and name_evidence(rec)):
            rec.placement = None
            continue
        else:
            section = assign_section(rec.scores, asked, tube)
            # (R7) an accessory or a worn gun is only believed when its page names the gun
            if named is not None and section in ("accessories", "wear") and not named(rec):
                rec.placement = None
                continue
            # (0.26.1) a video, a pin or an encyclopedia page that names no gun of ours (AR180 field strip, a missile) is not believed on a
            # CLIP score alone
            if named is not None and section in ("closeups", "disassembled") and not named(rec) and candidate_is_mainstream(rec.candidate, sites):
                rec.placement = None
                continue
        site = domain_score(rec.candidate.domain, sites, learned)
        size = size_score(rec.width, rec.height) if rec.width and rec.height else 0.5
        prio = credits.is_priority(rec.candidate)  # a priority photographer is never ranked down as mainstream
        main = candidate_is_mainstream(rec.candidate, sites) and not prio
        if attachments_board and sites_mod.is_marketplace(rec.candidate.domain):
            main = True  # shop listings (Wildberries, AliExpress, Ozon, Temu) rank below everything else on an attachment board
        score = rank_score(rec.scores, section, site, size) + (credits.BONUS if prio else 0.0) + (name_bonus(rec) if name_bonus else 0.0)
        if section == "patents":
            score = 1.0 - i / 10000  # the sheets of one patent stay together, in the order the index lists them
        if asked and section == "wear":  # best match to the asked condition first; surplus / used-gun auctions rank up
            from wrf import condition

            match = max((rec.scores.condition.get(c, 0.0) for c in asked), default=0.0)
            score = 0.6 * match + 0.4 * score + (0.05 if condition.is_auction(rec.candidate.domain) else 0.0)
        # sharp full-size, sharp small, blurry full-size, blurry small
        out[section].append((2 * rec.scores.blurry + rec.scores.small, main, score, i, rec))

    entries = [t for name in SECTIONS for t in out[name]]
    # R7: mostly video thumbnails: they go after the other sites' pictures (never removed)
    if sum(1 for t in entries if is_thumbnail(t[4])) * 2 > len(entries):
        for name in SECTIONS:
            out[name] = [(t[0], True, t[2], t[3], t[4]) if is_thumbnail(t[4]) else t for t in out[name]]
    sides = orient_side(out["side"], left_hand, attachments_board)
    board: dict[str, list[ImageRecord]] = {}
    for name in SECTIONS:
        # sharp before blurry, other sites before the mainstream group, then best score
        if asked and name == "wear":  # sub-labels: the asked conditions first (in the order typed), then the others
            order = list(asked)

            def group(rec) -> int:
                lab = condition_label(rec.scores, asked)
                return order.index(lab) if lab in order else len(order) + (0 if lab != "other" else 1)

            ranked = sorted(out[name], key=lambda t: (t[0], t[1], group(t[4]), -t[2], t[3]))
        elif name == "attachments":  # sub-labels Optics / Suppressors & muzzle devices / Lights & lasers / Grips, bipods & stocks
            # (R8: about 10 on a gun board)
            ranked = sorted(out[name], key=lambda t: (attachments.GROUP_ORDER.index(attachments.GROUP.get(t[4].scores.attach, attachments.GROUP_ORDER[0])), t[0], t[1], -t[2], t[3]))[:config.ATTACH_CAP]
        elif name == "side" and sides:  # left side first, then right side, then everything else; inside a group the usual order
            ranked = sorted(out[name], key=lambda t: (orientation.LABELS.index(t[4].scores.orient), t[0], t[1], -t[2], t[3]))
        else:
            ranked = sorted(out[name], key=lambda t: (t[0], t[1], -t[2], t[3]))
        for rank, (_, _, score, _, rec) in enumerate(ranked, start=1):
            rec.placement = Placement(section=name, rank=rank, score=round(score, 4),
                                      label=condition_label(rec.scores, asked) if asked and name == "wear" else ("side:" + rec.scores.orient if name == "side" and sides else (attachments.GROUP.get(rec.scores.attach, "") if name == "attachments" else "")))
        board[name] = [rec for *_, rec in ranked]
    return board
