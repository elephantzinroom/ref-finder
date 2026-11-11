"""Constants, .env loading and the user-editable site list."""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


# Repo root when running from a source checkout (src/wrf/config.py -> repo).
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Installed (PyInstaller) app: read-only files sit next to the exe, everything the app writes goes to the user's folders.
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).parent if FROZEN else PROJECT_ROOT
DATA_DIR = Path(os.environ["WRF_DATA_DIR"]) if os.environ.get("WRF_DATA_DIR") else (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "WeaponReferenceFinder") if FROZEN else PROJECT_ROOT  # (WRF_DATA_DIR: developer panel runs in a fresh folder, tools/panel.py)
SITES_FILE = APP_DIR / "config" / "sites.toml"
ENV_FILE = DATA_DIR / ".env"
SAVED_PAGES_DIR = DATA_DIR / "saved_pages"  # developer test aid (saved_pages.py), gitignored, never shipped
SETTINGS_FILE = DATA_DIR / "settings.json"  # board size etc., local and gitignored
CACHE_DIR = DATA_DIR / "cache"
OUTPUT_DIR = (Path.home() / "Documents" / "WeaponReferenceFinder" / "output") if FROZEN else PROJECT_ROOT / "output"


# Quality and download limits (tune on fixtures / real runs).
MIN_LONG_SIDE = 1200  # px, long side of the image
SMALL_MIN_LONG_SIDE = 800  # px: the floor when the "Small pictures" filter is switched off (E1); such pictures must be sharp and rank below full-size ones
BLUR_THRESHOLD = 100.0  # Laplacian variance at 800 px long side; below = blurry (untuned on real photos)
MAX_QUERIES = 12  # search budget per run (engines get rate-limited, so the budget stays small)
QUERY_DELAY = 1.0  # seconds between search queries (engines suspend us when hammered)
# Extra queries aimed at detail shots, appended to the gun name (spread over MAX_QUERIES).
DETAIL_TERMS = ("close up", "field strip", "receiver markings", "disassembled", "macro", "left side")
LONG_SITE_SECONDS = 150.0  # polite waiting one site with a long Crawl-delay may use in a normal run: it gets that many pictures / pages, not none
LONG_CRAWL_DELAY = 10.0  # seconds: sites asking for more are skipped in a normal run (allowed by the Deeper search)
MAX_UPGRADES = 25  # source pages followed per run to find full-size originals
SIZE_FULL_SIDE = 4000  # px long side that earns the full size score in ranking

# Sorting thresholds on CLIP probabilities (all untuned until real photos, T11).
PERSON_MIN = 0.85  # subject_clip.py: a person is the subject and no gun is visible (portrait, selfie, hunter with game, group photo)
SUGGESTIVE_MIN = 0.75  # subject_clip.py: glamour / swimwear / lingerie shot: always dropped
ILLUSTRATION_SOFT = 0.5  # (0.28.6) illustration look and person subject, both from here, drop together
ILLUSTRATION_MIN = 0.8  # subject_clip.py: anime / cartoon / digital painting / AI-art look that is not a technical drawing
MAGAZINE_MIN = 0.85  # magazines.py: a magazine is the subject of the picture (against a whole gun, a person, a shop, a printed magazine cover)
PAGE_SURPLUS_PENALTY = 0.6  # rank score taken off a picture beyond MAX_PER_PAGE of its page (below every other picture, but never removed)
PROP_PENALTY = 0.4  # rank_bonus.py: imfdb.org (movie props) ranks after the real photographs unless the search asks for a film
TITLE_CARD_MIN = 0.05  # title_card.py: share of the thumbnail covered by big coloured overlay letters
TITLE_CARD_PENALTY = 0.3  # rank score taken off such a thumbnail (it stays on the board, after the clean ones)
STYLE_MIN = 0.65  # ar_style.py: this much "the other AR-15 style" ranks a picture down
STYLE_PENALTY = 0.5  # rank score taken off it (below every picture of the right style)
VARIANT_BONUS = 0.35  # rank score added to a picture whose title / address names the exact variant that was typed (SR-3M, AK-74M, MP7A1)
NAMED_ENOUGH = 30  # pictures naming the gun in their title / address from which a gun counts as well covered (rivals.evidence_filter)
RIGHT_GUN_UNKNOWN = 0.97  # for an unknown or obscure name: the gun score a picture needs when its title / address does not name the gun. CLIP cannot tell guns apart (a S&W revolver scored 0.87 on a Kolibri board), so in practice the name must be there: never pad a board with weak matches
RIGHT_GUN_MIN = 0.3  # below this the image is not the requested gun (6-way softmax)
CLOSEUP_MIN = 0.7  # "close-up of part of the gun" probability
# Disassembled / field-stripped / parts laid out (CLIP mean-prompt 2-way, classify.DISASSEMBLED_PROMPTS). On 48 search
# images for "field strip / disassembled parts" vs 48 for plain gun photos: AUC 0.915; at 0.8 it caught 38 of 48 and took
# 1 of 48 plain photos, at 0.9 27 of 48 and none. 0.8 filled the section with 257 accessory shots (magazines, cleaning
# kits) on a 442-picture Swiss gallery, so the threshold is 0.9. Text terms (disassembled.py) raise the score to this value.
ACTION_PERSON_MIN = 0.5  # action_shots.py: people are the main subject (CLIP) - the gun is then a small part of the frame (the app has no gun detector, so this stands for "the gun covers under about 15 %")
DARK_MEAN = 0.2  # a picture whose mean grey level is below this is too dark to be a reference
DISASSEMBLED_MIN = 0.9
# "worn, scratched gun" probability that puts a whole gun in `wear`. It is a two-way question (worn vs clean), so plain clean product photos
# score 0.5-0.8 on it and took front / top views away from `orthos` (a top view at 0.89 went to wear on worn 0.79). Only a CLEARLY worn
# picture goes to wear now; everything else falls through to orthos / side / angles.
WEAR_CLOSEUP_MIN = 0.3  # R7b: a Wear picture must also be a close view of the finish (closeup score at least this): a whole old rifle in a museum is a side picture, not a wear picture (25 of 68 Wear pictures of the 0.18.0 panel were whole guns)
WORN_MIN = 0.9
GUN_RULES = os.environ.get("WRF_GUN_RULES", "on") != "off"  # the wrong-gun rules (name check, rival margin, cluster check, feed pages, related blocks); "off" only for A/B tests
RIVAL_MARGIN_MIN = -2.0  # a picture that looks this much more like a rival gun (of another type) than like ours is dropped (checked on SPAS-12: keeps 53 of 54 right ones)
CLUSTER_MIN = 0.92  # a picture whose text does not name the gun must be this similar (mean of its 3 nearest) to the pictures whose text does
SIMILAR_MIN = 0.92  # rare guns (reference_match.py): an unnamed picture counts as named when the mean cosine to its 3 nearest named pictures reaches this (same bar as CLUSTER_MIN)
SIMILAR_SEEDS = 5  # ... needs this many named pictures that passed every filter
SIMILAR_MAX = 30  # ... and adds at most this many
CLUSTER_SEEDS = 8  # ... and the check only runs when at least this many pictures name the gun
OTHER_TYPE_MIN = 0.9  # probability of ANOTHER gun type (pistol / rifle / SMG / shotgun, gun_type.py) needed to drop a picture ...
OWN_TYPE_MAX = 0.1  # ... while the searched gun's own type stays below this
OTHER_TYPE_STRICT = 0.99  # shotgun vs rifle / SMG (long guns that fool a small CLIP model): probability of the other type ...
OWN_TYPE_STRICT = 0.01  # ... and the most the searched type may have
DRAWING_PAGE_MIN = 0.5  # CLIP probability that a rendered PDF page is a drawing / exploded view / parts table (a first page needs 0.3 more: covers)
ATTACH_MOUNTED_MIN = 0.6  # attachments.py / attach_clip.py: a gun is in the picture (the attachment is mounted on it)
ATTACH_CAP = 10  # sorter.py: the Attachments section of a gun board ("Include attachments", R8) holds about this many pictures
ATTACH_VIEW_MIN = 0.3  # the best of the 6 attachment views must reach this (6-way softmax); below it the picture goes to Other angles
ERA_YEAR = 1950  # guns designed before this year get era routing: the historical sources (regions.toml `historical = true`) take a larger share of the queries (G3)
HISTORICAL_GLOBAL = 4  # ... museum seeds searched for such a gun, instead of MAX_GLOBAL_SEEDS (2)
UI_SURE = 0.9  # game_ui.py: a picture this sure to be a game inventory / HUD screen is dropped without reading it (measured: the Tarkov frame on the ASh-12 board 0.98; the highest of 267 board pictures from 6 guns 0.22)
UI_READ_ALL = 40  # game_ui.py: boards with fewer pictures read all of them for game-UI signs; bigger ones the 40 most UI / render-like
UI_READ_MIN = 0.1  # game_ui.py: a picture is read for game-UI signs only from this CLIP ui score ...
UI_READ_GAME_MIN = 0.5  # ... or from this game / render score (F5: in 7 runs and 1661 pictures the reading removed nothing CLIP had not flagged; 70% of the pictures score below both)
OCR_GAME_MIN = 0.6  # CLIP game / render score from which a picture's text is read (ocr_games.py)
UNRELATED_SURE = 0.95  # one single unrelated prompt (relevance.pair_scores) this sure drops the picture too
UNRELATED_MIN = 0.7  # unrelated-object probability (relevance.py) above which a picture is dropped, whatever its text says (loose; calibrated 2026-10-22)
ACCESSORY_MARGIN = 0.5  # an accessory must beat the gun score (right_gun) by this much, not only pass ACCESSORY_MIN: AK field-strip frame 0.95 vs gun 0.99, SVD thread 0.92 vs 0.50 stay normal pictures
ACCESSORY_MIN = 0.8  # accessory-on-its-own probability (accessories.py) above which a picture is an accessory
DRAWING_MIN = 0.8  # drawing / scanned-page probability above which a picture goes to Diagrams, whatever else it looks like
CONDITION_MIN = 0.65  # wear-condition probability (condition search only, wear_clip.py) that puts a picture in the wear section
# Angle sections (checked by eye on 92 real whole-gun images, see DECISIONS):
STRAIGHT_MIN = 0.35  # side-profile probability needed for `side` (R6: 0.45 left 56 of 100 clean profiles of the 0.18.0 panel boards in Other angles; 0.35 with the limits below: 16)
ORTHO_MIN = 0.6  # front/rear/top probability needed for `orthos` (strict; "front" fires on
# any foreshortened or diagonal shot, so below this the image is an other-angle)
OBLIQUE_MIN = 0.9  # flat-vs-oblique contrast: at or above this a shot is never a side profile (R6: was 0.65)
SIDE_MODEL_SURE = 1.0  # 0.21.1: the side model (orientation.py) decides Side against Other angles: a picture it reads with |score| of at least this (and no strong oblique look) is a Side picture; checked on 207 Colt 1911 pictures: almost every Other-angles picture at 1.2 or more was a plain profile
THREE_QUARTER_MIN = 0.3  # three-quarter probability that, with the ratio below, means angles (R6: was 0.2)
THREE_QUARTER_RATIO = 1.0  # ...when it is at least this fraction of the side probability (R6: was 0.7)
TAKEN_APART_MIN = 0.8  # subject_clip.taken_apart: the gun is taken apart or only a frame / receiver (held-out at 0.8: 13 of 22 found, 2 of 161 whole guns wrongly called taken apart; at 0.5 it moved 77 of 723 board pictures, many of them hands, shooters and whole Kolibri pistols)
WHOLE_GUN_MIN = 0.5  # subject_clip.whole_gun: the whole gun is in the frame, so a picture is never a close-up (held-out: 172 of 180 whole guns recognised, 10 of 55 detail shots wrongly called whole)
ORTHO_PERSON_MAX = 0.9  # a person as the main subject (CLIP, subject_clip.main_person) keeps a picture out of Orthos: 0.94-0.98 for soldiers firing a Carl Gustaf / RPG-7, at most 0.82 for 37 real front views
ORTHO_TUBE_MIN = 0.85  # R6: front / rear / top probability a TUBE weapon (RPG-7, Carl Gustaf) needs: the long round tube read as a front view (20 side / firing shots in the RPG-7 Orthos)
# Content filter, two scores. `blood` (narrow contrast, classify.BLOOD_PROMPTS): the real
# red-splatter AR-15 photo scored 0.48-0.75 in five crops, every other real image <= 0.10
# (one off-topic red-lit concert photo 0.74), so 0.25 leaves ~2x margin on both sides.
# `unsafe` (gore, injury, dead body, nudity): confident hits sit at 0.5+; below that the
# broad prompt set also fires on harmless vests and clothing.
BLOOD_MAX = 0.25
UNSAFE_MAX = 0.5
# Collage / infographic / multi-gun / text-heavy probability. Checked by eye on 196 real
# images: above 0.7 about 23 of 25 were real collages or charts; below 0.5 mostly single guns.
COLLAGE_MAX = 0.7
# Airsoft/toy/replica look (CLIP image layer). On 59 airsoft-search vs 232 real-gun images:
# 0.85 caught 27% of airsoft and wrongly dropped 5.6% of real guns; 0.9 caught 8% / 3.0%.
# The text layer (blocklist.py) catches ~73% of airsoft results, so this is a backstop.
FAKE_MAX = 0.85
# Video game / 3D render look (CLIP image layer, classify.GAME_PROMPTS). On 143 game-search vs 236
# real-gun images: 0.9 caught 72 of 143; the 11 real-set images it flagged were renders as well.
GAME_MAX = 0.9
GAME_LOW = 0.8  # (0.28, item 14: a CS model site scored 0.87 and stayed) from here a picture is dropped when the app is not sure it is the right gun (right-gun score under GAME_LOW_RIGHT_MAX); real studio photos keep a high right-gun score
GAME_LOW_RIGHT_MAX = 0.7
GAME_BAND_MIN, GAME_BAND_RIGHT_MAX = 0.6, 0.5  # 0.6 - 0.8: dropped together with a right-gun score under 0.5
GAME_THUMB_MAX = 0.55  # R7: the render limit for YouTube thumbnails and for pages whose text mentions a game (real studio photos from rps.net / Athlon / RIA scored 0.94-0.97, so the general limit stays 0.9)
FAKE_SURE = 0.97  # 0.20.6: the toy / replica LOOK drops a picture on its own only at this score (and never on a trusted photo site, trusted.py); below it, a picture is dropped only when its page text agrees (toy, airsoft, replica words), else it is kept and ranked lower
GAME_SURE = 0.97  # the same for the render look (a YouTube thumbnail and a page that mentions a game keep GAME_THUMB_MAX)
LOOK_PENALTY = 0.3  # rank-down of a picture whose toy / render look was over the limit but not sure and not agreed by its text
MAX_BYTES = 25 * 1024 * 1024  # download size cap
REQUEST_TIMEOUT = 20.0  # seconds
CONNECT_TIMEOUT = 8.0  # seconds to reach a site before giving up on that try
FILE_DEADLINE = 90.0  # hard limit for one picture, however slowly it trickles in
PAGE_DEADLINE = 60.0  # hard limit for one web page (including its delays)
DEAD_AFTER = 3  # a site that does not answer this many times in a row is given up for the run
DOMAIN_DELAY = 1.0  # seconds between requests to the same domain
CDN_DELAY = 0.25  # seconds between requests to a known image CDN (regions.toml [download] cdn_hosts) ...
CDN_PARALLEL = 3  # ... with up to this many open at once
EARLY_MARGIN = 1.0  # early stop: enough once board size x (1 + this) pictures passed the size and sharpness checks (not for Max or the Deeper search). The plan said 0.3, but on AK-74 at 60 that left 56 on the board: about half of the checked pictures are lost later (duplicates, wrong gun, filters)
MAX_DOMAIN_SHARE = 0.3  # gather.cap_per_domain: the share of the board one site may fill before the rest of its pictures ranks last
MAX_PER_PAGE = 8  # most pictures kept from ONE page (a gunszip.org listing filled 48 G3 close-ups): the best-scored ones stay (pipeline.cap_per_page)
MAX_PER_HOST = 25  # most pictures downloaded from one image host per batch for a 60-picture board (a host is read one file per DOMAIN_DELAY)
from wrf import version as _version  # noqa: E402

# THE one place to change before the release: the project address every request tells the sites it comes from (a project page, never an email or a person).
CONTACT_URL = "https://example.invalid/weapon-reference-finder"
# ... and where the update notifier looks for version.json (updates.py; a small public file: latest version, date, one line "what's new", the download page). Hosting is not decided: set it before the release.
VERSION_URL = "https://example.invalid/weapon-reference-finder/version.json"
CONTACT_EMAIL = "contact@example.invalid"  # (0.28.7) placeholder until launch: the developer's contact address shown in About
GUMROAD_URL = "https://example.invalid/gumroad-profile"  # placeholder until launch: the Gumroad profile
VERSION_URL_ENV = "WRF_VERSION_URL"  # (0.28) test override: the update check asks this address instead (tools/update_test_server.py serves one on this PC)


def version_url() -> str:
    """The address of version.json: the one set in WRF_VERSION_URL when that variable is set (for tests), else VERSION_URL."""
    import os

    return os.environ.get(VERSION_URL_ENV, "").strip() or VERSION_URL
DOWNLOAD_URL = "https://example.invalid/weapon-reference-finder/download"  # the buyer's library (Gumroad): a placeholder until the launch; version.json may carry the real "url"
CHANGELOG_URL = "https://example.invalid/weapon-reference-finder/changelog"  # "What's new"; version.json may carry "changelog_url"
# Wikimedia (and other sites) refuse the old "WeaponRefFinder/0.1": a name with the real version and the contact address
USER_AGENT = f"WeaponReferenceFinder/{_version.version()} (+{CONTACT_URL}; reference-photo tool for 3D artists)"

PRIORITIES = ("high", "medium", "low")


@dataclass(frozen=True)
class Site:
    domain: str
    priority: str = "medium"
    note: str = ""


@dataclass(frozen=True)
class SiteList:
    sites: list[Site] = field(default_factory=list)
    mainstream: list[str] = field(default_factory=list)


def load_env(path: Path | None = None) -> dict[str, str]:
    """Read a .env file into a dict without touching os.environ.

    Missing file or empty values are simply absent from the result.
    """
    values: dict[str, str] = {}
    try:
        text = (path or ENV_FILE).read_text(encoding="utf-8-sig")
    except OSError:
        return values
    for line in text.splitlines():  # KEY=value lines; "#" comments and blank lines are skipped, matching quotes are removed (developer SearXNG option only: no keys, no accounts)
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key.strip().removeprefix("export ").strip() and value:
            values[key.strip().removeprefix("export ").strip()] = value
    return values


def load_sites(path: Path | None = None) -> SiteList:
    """Load config/sites.toml. Unknown priorities raise ValueError."""
    with open(path or SITES_FILE, "rb") as fh:
        data = tomllib.load(fh)
    sites = []
    for entry in data.get("site", []):
        priority = entry.get("priority", "medium")
        if priority not in PRIORITIES:
            raise ValueError(f"bad priority {priority!r} for {entry.get('domain')!r}")
        sites.append(
            Site(
                domain=entry["domain"].lower(),
                priority=priority,
                note=entry.get("note", ""),
            )
        )
    mainstream = [d.lower() for d in data.get("mainstream", {}).get("domains", [])]
    return SiteList(sites=sites, mainstream=mainstream)
