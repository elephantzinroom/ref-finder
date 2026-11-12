"""Plain data containers passed between pipeline stages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


_PERCENT_RUN = re.compile(r"%(?:25)+(?=[0-9A-Fa-f]{2})")
_PERCENT_TAIL = re.compile(r"%(?:25){2,}")


def collapse_percent(url):
    """(0.26) An address that was percent-encoded again and again ("%252525...": a link that is encoded once more by every page it passes through) is decoded back to one level, once."""
    if not url or "%2525" not in url:
        return url
    return _PERCENT_TAIL.sub("%25", _PERCENT_RUN.sub("%", url))


@dataclass
class Candidate:
    """One image a provider found, before anything is downloaded."""

    image_url: str
    page_url: str | None
    domain: str
    width: int | None
    height: int | None
    source: str  # provider name
    title: str = ""  # the result's title, used by the text filters
    region: str = ""  # region of the planner query that found it ("" = a global query)
    fallback_url: str = ""  # the original URL when image_url was rewritten to a bigger version (fullsize.py)
    original_url: str = ""  # the search result's image URL when the picture came from a copy (recover.py)
    via: str = ""  # how it was fetched when not the normal way: "yandex" | "archive" (sources.csv fetched_via)
    query: str = ""  # the search query (and site) that found it; page expansion / archive pictures keep their source instead
    credit: str = ""  # priority photographer found on the file page (credits.py), e.g. "Vitaly V. Kuzmin"
    licence: str = ""  # the item's own licence read from its page (museum_pages.py, Europeana); beats the site-wide text of regions.toml [licenses]
    pattern: str = ""  # the planner's query pattern that found it first (regions_base.query_pattern), for yield learning and the query-budget test (0.22)
    also_found: list = field(default_factory=list)  # the patterns of the other queries that returned the SAME picture (they are not counted as new results)
    alt: str = ""  # the picture's own alt / title text and caption on its page (expand_page.py): says which gun it shows when the page names two

    def __post_init__(self) -> None:
        self.image_url, self.page_url = collapse_percent(self.image_url), collapse_percent(self.page_url)


@dataclass
class Scores:
    """CLIP and quality scores, all in [0, 1] unless noted."""

    right_gun: float = 0.0
    angle: dict[str, float] = field(default_factory=dict)  # view name -> probability
    closeup: float = 0.0
    worn: float = 0.0
    unsafe: float = 0.0  # gore / injury / dead body / nudity (content filter)
    blood: float = 0.0  # blood splatter or stains (content filter, own narrower contrast)
    disassembled: float = 0.0  # field strip / exploded / parts laid out (own board section)
    fake: float = 0.0  # airsoft / toy / replica / prop (image layer of the fake filter)
    game: float = 0.0  # video game screenshot / 3D render / promo art (image layer)
    oblique: float = 0.0  # 0 = flat straight-on profile, 1 = oblique/foreshortened view
    collage: float = 0.0  # collage / infographic / multi-gun comparison / text-heavy
    clutter: float = 0.0  # cluttered or lifestyle scene instead of a clean gun shot
    accessory: float = 0.0  # an accessory on its own (pouch, holster, bayonet, sling, case ...) against the gun or a part of it (accessories.py)
    accessory_forced: bool = False  # a rifle grenade (words in the title): an accessory whatever the scores say
    attach: str = ""  # the picture's text names an attachment of this board: its type (optic, suppressor, ...); exempt from the gun rules (attachments.py)
    attach_name: str = ""  # ... and which one
    vintage_style: float = 0.0  # AR-15 searches: looks like the military / vintage rifle (carry handle, triangular handguard) against the modern one (ar_style.py)
    attach_mounted: float = 0.0  # the attachment is mounted on a gun, against on its own (attach_clip.py)
    attach_view: dict[str, float] = field(default_factory=dict)  # side | top | ends | mounts | markings | angled (6-way softmax, attach_clip.py)
    ui: float = 0.0  # a game inventory / stats / HUD screen against a real photograph (game_ui.py); only orders the OCR reading
    ui_signs: str = ""  # the game-UI signs read out of the picture when it was dropped (game_ui.py)
    game_text: str = ""  # the game title / studio word read out of the picture (ocr_games.py); empty when none
    orient: str = ""  # side-view orientation: left | right | other | left_hand (orientation.py); "" = not a Side picture
    orient_thick: float = 0.0  # + : the right end is thicker (muzzle left)
    orient_grip: float = 0.0  # + : grip / magazine in the right half
    orient_conf: float = 0.0
    orient_why: str = ""  # the reason, for the debug report
    side_score: float = 0.0  # the side model's score (+ = muzzle left), read for pictures the view check would put in Other angles (sorter.read_sides)
    side_read: bool = False
    title_card: float = 0.0  # YouTube thumbnail: share covered by big coloured overlay letters (title_card.py)
    site_surplus: bool = False  # beyond the per-domain share of the board (gather.cap_per_domain): ranked after the others
    page_surplus: bool = False  # beyond MAX_PER_PAGE pictures of one page: ranked after all others (gather.cap_per_page)
    magazine: float = 0.0  # a magazine (box / drum) is the subject of the picture (magazines.py)
    mount_named: bool = False  # a mount is named in the title: on an attachment board it goes to the Mounts section (accessories.mount_hit)
    part_named: bool = False  # a part / accessory is named in the title (handguard, drum, case, sling, mag): never Side / Orthos / Other angles (accessories.part_hit)
    taken_apart: float = 0.0  # the gun is taken apart, or a frame / receiver without slide or barrel: Disassembled (subject_clip.trained_scores, data/taken_apart.json)
    look_soft: float = 0.0  # the toy / render look was over its limit but the picture was kept (trusted-site rule, page text does not agree): ranked lower (rank_bonus)
    whole_gun: float = 0.0  # the WHOLE gun is in the frame (muzzle to grip / stock): never a close-up (subject_clip.whole_gun, data/whole_gun.json)
    brightness: float = 1.0  # the picture's mean grey level, 0..1 (checks.basic): a dark action shot goes to the extra folder (action_shots.py)
    action: bool = False  # an action shot: people are the main subject and the gun is small in the frame (action_shots.mark)
    dark: bool = False  # ... and too dark to be a good reference
    main_person: float = 0.0  # a person is the main subject even though a gun is visible (a soldier firing it): never in Orthos (subject_clip.py)
    person: float = 0.0  # a person is the subject, no gun visible (subject_clip.py)
    suggestive: float = 0.0  # glamour / swimwear / lingerie look (subject_clip.py)
    illustration: float = 0.0  # anime / cartoon / painting / AI-art look against a photo and a technical drawing (subject_clip.py)
    never_max: float = 0.0  # the strongest 'helicopter / tank / ship / camera / case / car' prompt against the firearm side (clip_prompts.NEVER_EXEMPT): never exempt from the gate
    everyday: float = 0.0  # (0.28.8) the most everyday-looking prompt (cable, car, phone, building ...) against the weapon prompts (relevance.look_scores, data/weapon_look.json)
    unrelated_max: float = 0.0  # the most unrelated-looking single prompt against firearm (relevance.pair_scores): a sword, an oil bottle, an ad
    unrelated: float = 0.0  # not about firearms at all (electronics, appliances, clothing, medals, militaria ...) against firearm / part / drawing (relevance.py)
    drawing: float = 0.0  # a drawing, blueprint or scanned book page against a photograph (goes to Diagrams)
    condition: dict[str, float] = field(default_factory=dict)  # wear-condition probabilities (only filled for a condition search)
    rival: float = 0.0  # how much more it looks like the searched gun than like the best rival gun of another type (CLIP logit units, rivals.py); 0 = not scored
    blur: float = 0.0  # raw Laplacian variance, not normalised
    blurry: bool = False  # below the sharpness floor but kept (blurry filter switched off): ranks last
    small: bool = False  # 800-1199 px on the long side, kept because the small-pictures filter is off (E1): ranks below every full-size picture


@dataclass
class Placement:
    """Where an image ended up on the board."""

    section: str  # side | orthos | angles | closeups | wear
    rank: int  # 1-based inside the section
    score: float = 0.0  # ranking score inside the section (0-1)
    label: str = ""  # sub-label inside the section (the wear condition for a condition search)


@dataclass
class ImageRecord:
    """A downloaded image moving through checks, scoring and sorting."""

    candidate: Candidate
    path: Path | None = None  # cached file on disk
    width: int = 0
    height: int = 0
    scores: Scores = field(default_factory=Scores)
    placement: Placement | None = None
    embedding: object = None  # CLIP image embedding (unit vector), kept for the run's cluster check (stages.consensus)
