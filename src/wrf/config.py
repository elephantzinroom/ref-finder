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
# (WRF_DATA_DIR: developer panel runs in a fresh folder, tools/panel.py)
DATA_DIR = Path(os.environ["WRF_DATA_DIR"]) if os.environ.get("WRF_DATA_DIR") else (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "WeaponReferenceFinder") if FROZEN else PROJECT_ROOT
SITES_FILE = APP_DIR / "config" / "sites.toml"
ENV_FILE = DATA_DIR / ".env"
SAVED_PAGES_DIR = DATA_DIR / "saved_pages"  # developer test aid (saved_pages.py), gitignored, never shipped
SETTINGS_FILE = DATA_DIR / "settings.json"  # board size etc., local and gitignored
CACHE_DIR = DATA_DIR / "cache"
OUTPUT_DIR = (Path.home() / "Documents" / "WeaponReferenceFinder" / "output") if FROZEN else PROJECT_ROOT / "output"


# Quality and download limits (tune on fixtures / real runs).
MIN_LONG_SIDE = 1200  # px, long side of the image
# px: the floor when the "Small pictures" filter is switched off (E1); such pictures must be sharp and rank below full-size ones
SMALL_MIN_LONG_SIDE = 800
BLUR_THRESHOLD = 100.0  # Laplacian variance at 800 px long side; below = blurry (untuned on real photos)
MAX_QUERIES = 12  # search budget per run (engines get rate-limited, so the budget stays small)
QUERY_DELAY = 1.0  # seconds between search queries (engines suspend us when hammered)
# Extra queries aimed at detail shots, appended to the gun name (spread over MAX_QUERIES).
DETAIL_TERMS = ("close up", "field strip", "receiver markings", "disassembled", "macro", "left side")
# polite waiting one site with a long Crawl-delay may use in a normal run: it gets that many pictures / pages, not none
LONG_SITE_SECONDS = 150.0
LONG_CRAWL_DELAY = 10.0  # seconds: sites asking for more are skipped in a normal run (allowed by the Deeper search)
MAX_UPGRADES = 25  # source pages followed per run to find full-size originals
SIZE_FULL_SIDE = 4000  # px long side that earns the full size score in ranking

# Sorting thresholds on CLIP probabilities (all untuned until real photos, T11).
PERSON_MIN = 0.85  # subject_clip.py: a person is the subject and no gun is visible (portrait, selfie, hunter with game, group photo)
SUGGESTIVE_MIN = 0.75  # subject_clip.py: glamour / swimwear / lingerie shot: always dropped
ILLUSTRATION_SOFT = 0.5  # (0.28.6) illustration look and person subject, both from here, drop together
ILLUSTRATION_MIN = 0.8  # subject_clip.py: anime / cartoon / digital painting / AI-art look that is not a technical drawing
# magazines.py: a magazine is the subject of the picture (against a whole gun, a person, a shop, a printed magazine cover)
MAGAZINE_MIN = 0.85
PAGE_SURPLUS_PENALTY = 0.6  # rank score taken off a picture beyond MAX_PER_PAGE of its page (below every other picture, but never removed)
PROP_PENALTY = 0.4  # rank_bonus.py: imfdb.org (movie props) ranks after the real photographs unless the search asks for a film
TITLE_CARD_MIN = 0.05  # title_card.py: share of the thumbnail covered by big coloured overlay letters
TITLE_CARD_PENALTY = 0.3  # rank score taken off such a thumbnail (it stays on the board, after the clean ones)
STYLE_MIN = 0.65  # ar_style.py: this much "the other AR-15 style" ranks a picture down
STYLE_PENALTY = 0.5  # rank score taken off it (below every picture of the right style)
VARIANT_BONUS = 0.35  # rank score added to a picture whose title / address names the exact variant that was typed (SR-3M, AK-74M, MP7A1)
NAMED_ENOUGH = 30  # pictures naming the gun in their title / address from which a gun counts as well covered (rivals.evidence_filter)
# ... and the share of the scored pictures that must name it; below it the engines answered with something else (rivals.evidence_filter)
NAMED_SHARE = 0.20
# for an unknown or obscure name: the gun score a picture needs when its title / address does not name the gun. CLIP cannot tell guns apart
# (a S&W revolver scored 0.87 on a Kolibri board), so in practice the name must be there: never pad a board with weak matches
RIGHT_GUN_UNKNOWN = 0.97
RIGHT_GUN_MIN = 0.3  # below this the image is not the requested gun (6-way softmax)
CLOSEUP_MIN = 0.7  # "close-up of part of the gun" probability
# Disassembled / field-stripped / parts laid out (CLIP mean-prompt 2-way, classify.DISASSEMBLED_PROMPTS). On 48 search
# images for "field strip / disassembled parts" vs 48 for plain gun photos: AUC 0.915; at 0.8 it caught 38 of 48 and took
# 1 of 48 plain photos, at 0.9 27 of 48 and none. 0.8 filled the section with 257 accessory shots (magazines, cleaning
# kits) on a 442-picture Swiss gallery, so the threshold is 0.9. Text terms (disassembled.py) raise the score to this value.
# action_shots.py: people are the main subject (CLIP) - the gun is then a small part of the frame (the app has no gun detector, so this
# stands for "the gun covers under about 15 %")
ACTION_PERSON_MIN = 0.5
DARK_MEAN = 0.2  # a picture whose mean grey level is below this is too dark to be a reference
DISASSEMBLED_MIN = 0.9
# "worn, scratched gun" probability that puts a whole gun in `wear`. It is a two-way question (worn vs clean), so plain clean product photos
# score 0.5-0.8 on it and took front / top views away from `orthos` (a top view at 0.89 went to wear on worn 0.79). Only a CLEARLY worn
# picture goes to wear now; everything else falls through to orthos / side / angles.
# R7b: a Wear picture must also be a close view of the finish (closeup score at least this): a whole old rifle in a museum is a side
# picture, not a wear picture (25 of 68 Wear pictures of the 0.18.0 panel were whole guns)
WEAR_CLOSEUP_MIN = 0.3
WORN_MIN = 0.9
# the wrong-gun rules (name check, rival margin, cluster check, feed pages, related blocks); "off" only for A/B tests
GUN_RULES = os.environ.get("WRF_GUN_RULES", "on") != "off"
# a picture that looks this much more like a rival gun (of another type) than like ours is dropped (checked on SPAS-12: keeps 53 of 54 right
# ones)
RIVAL_MARGIN_MIN = -2.0
# a picture whose text does not name the gun must be this similar (mean of its 3 nearest) to the pictures whose text does
CLUSTER_MIN = 0.92
# rare guns (reference_match.py): an unnamed picture counts as named when the mean cosine to its 3 nearest named pictures reaches this (same
# bar as CLUSTER_MIN)
SIMILAR_MIN = 0.92
SIMILAR_SEEDS = 5  # ... needs this many named pictures that passed every filter
SIMILAR_MAX = 30  # ... and adds at most this many
CLUSTER_SEEDS = 8  # ... and the check only runs when at least this many pictures name the gun
OTHER_TYPE_MIN = 0.9  # probability of ANOTHER gun type (pistol / rifle / SMG / shotgun, gun_type.py) needed to drop a picture ...
OWN_TYPE_MAX = 0.1  # ... while the searched gun's own type stays below this
OTHER_TYPE_STRICT = 0.99  # shotgun vs rifle / SMG (long guns that fool a small CLIP model): probability of the other type ...
OWN_TYPE_STRICT = 0.01  # ... and the most the searched type may have
# CLIP probability that a rendered PDF page is a drawing / exploded view / parts table (a first page needs 0.3 more: covers)
DRAWING_PAGE_MIN = 0.5
ATTACH_MOUNTED_MIN = 0.6  # attachments.py / attach_clip.py: a gun is in the picture (the attachment is mounted on it)
ATTACH_CAP = 10  # sorter.py: the Attachments section of a gun board ("Include attachments", R8) holds about this many pictures
ATTACH_VIEW_MIN = 0.3  # the best of the 6 attachment views must reach this (6-way softmax); below it the picture goes to Other angles
# guns designed before this year get era routing: the historical sources (regions.toml `historical = true`) take a larger share of the
# queries (G3)
ERA_YEAR = 1950
HISTORICAL_GLOBAL = 4  # ... museum seeds searched for such a gun, instead of MAX_GLOBAL_SEEDS (2)
# game_ui.py: a picture this sure to be a game inventory / HUD screen is dropped without reading it (measured: the Tarkov frame on the
# ASh-12 board 0.98; the highest of 267 board pictures from 6 guns 0.22)
UI_SURE = 0.9
UI_READ_ALL = 40  # game_ui.py: boards with fewer pictures read all of them for game-UI signs; bigger ones the 40 most UI / render-like
UI_READ_MIN = 0.1  # game_ui.py: a picture is read for game-UI signs only from this CLIP ui score ...
# ... or from this game / render score (F5: in 7 runs and 1661 pictures the reading removed nothing CLIP had not flagged; 70% of the
# pictures score below both)
UI_READ_GAME_MIN = 0.5
OCR_GAME_MIN = 0.6  # CLIP game / render score from which a picture's text is read (ocr_games.py)
UNRELATED_SURE = 0.95  # one single unrelated prompt (relevance.pair_scores) this sure drops the picture too
# unrelated-object probability (relevance.py) above which a picture is dropped, whatever its text says (loose; calibrated 2026-10-22)
UNRELATED_MIN = 0.7
# an accessory must beat the gun score (right_gun) by this much, not only pass ACCESSORY_MIN: AK field-strip frame 0.95 vs gun 0.99, SVD
# thread 0.92 vs 0.50 stay normal pictures
ACCESSORY_MARGIN = 0.5
ACCESSORY_MIN = 0.8  # accessory-on-its-own probability (accessories.py) above which a picture is an accessory
DRAWING_MIN = 0.8  # drawing / scanned-page probability above which a picture goes to Diagrams, whatever else it looks like
CONDITION_MIN = 0.65  # wear-condition probability (condition search only, wear_clip.py) that puts a picture in the wear section
# Angle sections (checked by eye on 92 real whole-gun images, see DECISIONS):
# side-profile probability needed for `side` (R6: 0.45 left 56 of 100 clean profiles of the 0.18.0 panel boards in Other angles; 0.35 with
# the limits below: 16)
STRAIGHT_MIN = 0.35
ORTHO_MIN = 0.6  # front/rear/top probability needed for `orthos` (strict; "front" fires on
# any foreshortened or diagonal shot, so below this the image is an other-angle)
OBLIQUE_MIN = 0.9  # flat-vs-oblique contrast: at or above this a shot is never a side profile (R6: was 0.65)
# 0.21.1: the side model (orientation.py) decides Side against Other angles: a picture it reads with |score| of at least this (and no strong
# oblique look) is a Side picture; checked on 207 Colt 1911 pictures: almost every Other-angles picture at 1.2 or more was a plain profile
SIDE_MODEL_SURE = 1.0
THREE_QUARTER_MIN = 0.3  # three-quarter probability that, with the ratio below, means angles (R6: was 0.2)
THREE_QUARTER_RATIO = 1.0  # ...when it is at least this fraction of the side probability (R6: was 0.7)
# subject_clip.taken_apart: the gun is taken apart or only a frame / receiver (held-out at 0.8: 13 of 22 found, 2 of 161 whole guns wrongly
# called taken apart; at 0.5 it moved 77 of 723 board pictures, many of them hands, shooters and whole Kolibri pistols)
TAKEN_APART_MIN = 0.8
# subject_clip.whole_gun: the whole gun is in the frame, so a picture is never a close-up (held-out: 172 of 180 whole guns recognised, 10 of
# 55 detail shots wrongly called whole)
WHOLE_GUN_MIN = 0.5
# a person as the main subject (CLIP, subject_clip.main_person) keeps a picture out of Orthos: 0.94-0.98 for soldiers firing a Carl Gustaf /
# RPG-7, at most 0.82 for 37 real front views
ORTHO_PERSON_MAX = 0.9
# R6: front / rear / top probability a TUBE weapon (RPG-7, Carl Gustaf) needs: the long round tube read as a front view (20 side / firing
# shots in the RPG-7 Orthos)
ORTHO_TUBE_MIN = 0.85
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
# (0.28, item 14: a CS model site scored 0.87 and stayed) from here a picture is dropped when the app is not sure it is the right gun
# (right-gun score under GAME_LOW_RIGHT_MAX); real studio photos keep a high right-gun score
GAME_LOW = 0.8
GAME_LOW_RIGHT_MAX = 0.7
GAME_BAND_MIN, GAME_BAND_RIGHT_MAX = 0.6, 0.5  # 0.6 - 0.8: dropped together with a right-gun score under 0.5
# R7: the render limit for YouTube thumbnails and for pages whose text mentions a game (real studio photos from rps.net / Athlon / RIA
# scored 0.94-0.97, so the general limit stays 0.9)
GAME_THUMB_MAX = 0.55
# 0.20.6: the toy / replica LOOK drops a picture on its own only at this score (and never on a trusted photo site, trusted.py); below it, a
# picture is dropped only when its page text agrees (toy, airsoft, replica words), else it is kept and ranked lower
FAKE_SURE = 0.97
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
# early stop: enough once board size x (1 + this) pictures passed the size and sharpness checks (not for Max or the Deeper search). The plan
# said 0.3, but on AK-74 at 60 that left 56 on the board: about half of the checked pictures are lost later (duplicates, wrong gun, filters)
EARLY_MARGIN = 1.0
MAX_DOMAIN_SHARE = 0.3  # gather.cap_per_domain: the share of the board one site may fill before the rest of its pictures ranks last
# most pictures kept from ONE page (a gunszip.org listing filled 48 G3 close-ups): the best-scored ones stay (pipeline.cap_per_page)
MAX_PER_PAGE = 8
# most pictures downloaded from one image host per batch for a 60-picture board (a host is read one file per DOMAIN_DELAY)
MAX_PER_HOST = 25
from wrf import version as _version  # noqa: E402

# THE one place to change before the release: the project address every request tells the sites it comes from (a project page, never an
# email or a person).
CONTACT_URL = "https://jansmoke.gumroad.com/l/reference-finder"
# ... and where the update notifier looks for version.json (updates.py; a small public file: latest version, date, one line "what's new",
# the download page). A secret GitHub Gist (tools/publish_update.ps1 updates it; buyers are never sent there).
VERSION_URL = "https://gist.githubusercontent.com/elephantzinroom/4ffe780da6d9c45f575568c230bf4416/raw/version.json"
CONTACT_EMAIL = "xdqw12@protonmail.com"  # the product's contact address shown in About (given by the user, 2026-11-14); never in the User-Agent
GUMROAD_URL = "https://jansmoke.gumroad.com"  # the Gumroad profile
# (0.28) test override: the update check asks this address instead (tools/update_test_server.py serves one on this PC)
VERSION_URL_ENV = "WRF_VERSION_URL"


def version_url() -> str:
    """The address of version.json: the one set in WRF_VERSION_URL when that variable is set (for tests), else VERSION_URL."""
    import os

    return os.environ.get(VERSION_URL_ENV, "").strip() or VERSION_URL
# the buyer's library (Gumroad: a signed-in buyer sees what they bought); version.json may carry another "url"
DOWNLOAD_URL = "https://gumroad.com/library"
CHANGELOG_URL = "https://jansmoke.gumroad.com/l/reference-finder"  # "What's new": the product page, never GitHub (the user, 2026-11-14); version.json may carry "changelog_url"
# Wikimedia (and other sites) refuse the old "WeaponRefFinder/0.1": a name with the real version and the contact address
USER_AGENT = f"WeaponReferenceFinder/{_version.version()} (+{CONTACT_URL}; reference-photo tool for 3D artists)"

# ==== Limits of single modules (cleanup step B3) ====
# Each module still has the name it always had (EXPAND_PAGES in expand.py); it now takes the value from here.
# Change a value HERE. Names are <MODULE>_<NAME>.
# ---- accessories.py ----
ACCESSORIES_TEXT_FLOOR = 0.3  # CLIP must already find the picture somewhat accessory-like before a word can raise it

# ---- ambiguity.py ----
AMBIGUITY_SHARE = 0.75  # of the titles of the first query without a weapon word ...
AMBIGUITY_TOPIC_SHARE = 0.4  # ... and a word that stands in this share of ALL the titles
AMBIGUITY_MIN_TITLES = 12

# ---- api_sources.py ----
API_SOURCES_THUMB_WIDTH = 2560  # one of the standard thumbnail widths of Wikimedia (0.26, A8)
API_SOURCES_GAP = 1.0  # seconds between two requests to one host
API_SOURCES_MAX_COMMONS_FILES = 120
API_SOURCES_MAX_MET_OBJECTS = 12
API_SOURCES_CACHE_DAYS = 7  # a Commons answer (file lists, picture addresses) is kept this long: the same gun again asks Wikimedia nothing

# ---- archive_docs.py ----
ARCHIVE_DOCS_MAX_QUERIES = 8
ARCHIVE_DOCS_MAX_ITEMS = 10
ARCHIVE_DOCS_MAX_NAMES = 8
ARCHIVE_DOCS_GRACE = 90  # seconds the last step (reading the downloaded documents) may still take when the run's time limit came first
ARCHIVE_DOCS_GRACE_DOCS = 4  # ... and then at most this many documents are read (about 18 s each)
ARCHIVE_DOCS_MAX_PDF_BYTES = 40 * 1024 * 1024
ARCHIVE_DOCS_MAX_WAYBACK = 3

# ---- archive_index.py ----
ARCHIVE_INDEX_MIN_SLUG = 5  # shorter names ("m1", "ak") would match half the archive

# ---- attach_orient.py ----
ATTACH_ORIENT_END = 0.12  # each end window is this share of the silhouette's length
# |end thickness difference| needed (scope objective bell against the eyepiece; light head against the tail cap)
ATTACH_ORIENT_MIN_THICK = 0.12
# a scope or light lying roughly horizontal is longer than tall (a scope with its mount below it is only about 1.5)
ATTACH_ORIENT_MIN_ASPECT = 1.4
ATTACH_ORIENT_MAX_TILT = 30.0

# ---- breadcrumb.py ----
BREADCRUMB_POISON_AFTER = 2  # crashes a picture must have been in flight at
BREADCRUMB_EXPIRE_DAYS = 30

# ---- cache.py ----
CACHE_KEEP_USED_DAYS = 7
CACHE_KEEP_REJECTED_DAYS = 90
CACHE_MAX_INDEX = 100_000

# ---- channels.py ----
CHANNELS_MAX_LOOKUPS = 12  # per run

# ---- checkerboard.py ----
CHECKERBOARD_BLOCK = 160  # side of the corner window (pixels at the picture's own size)
CHECKERBOARD_MIN_LEVEL = 100  # both squares must be light-to-mid grey (editors use white / light grey; dark themes mid / dark grey)
CHECKERBOARD_MATCH = 0.85  # share of the pixels that follow the checker rule
CHECKERBOARD_CORNERS_NEEDED = 2

# ---- checks.py ----
CHECKS_BLUR_MEASURE_SIDE = 800
CHECKS_MIN_SIDE = 8  # a picture thinner than this (a 1 px image, a 2000 x 1 strip) is not a photo and would give a zero-size resize

# ---- classify.py ----
CLASSIFY_BATCH_SIZE = 16

# ---- connectivity.py ----
CONNECTIVITY_DNS_SECONDS = 3.0

# ---- cooldown.py ----
COOLDOWN_HOURS = 24

# ---- credits.py ----
CREDITS_MAX_PAGES = 15
CREDITS_BONUS = 0.15  # added to the rank score of a priority photographer's image

# ---- dedupe.py ----
DEDUPE_MAX_DISTANCE = 8

# ---- direct.py ----
DIRECT_MAX_ITEMS = 6  # item pages followed per site

# ---- disassembled.py ----
DISASSEMBLED_TEXT_FLOOR = 0.5  # CLIP "taken apart" probability a picture needs before a title word may lift it to the bar

# ---- documents.py ----
DOCUMENTS_MAX_PDFS = 3  # per run
DOCUMENTS_MAX_SAVED_PDFS = 8  # per run when the PDFs are linked from a page the user saved
DOCUMENTS_MAX_BYTES = 50 * 1024 * 1024
DOCUMENTS_MAX_PAGES = 40  # pages looked at per PDF
DOCUMENTS_MAX_RENDERED = 10  # drawing pages rendered per PDF
DOCUMENTS_MAX_PHOTOS = 12  # embedded photos taken per PDF
DOCUMENTS_MIN_PHOTO_SIDE = 600  # smaller embedded pictures are icons, logos, thumbnails
DOCUMENTS_TEXT_MAX_CHARS = 350  # a page with less text than this counts as a drawing page
DOCUMENTS_RENDER_SCALE = 2.0  # 72 dpi x 2 = 144 dpi
DOCUMENTS_MIN_INK = 0.01  # less than 1 % of the page inked: blank
DOCUMENTS_COVER_INK = 0.30  # a first page that is this inked (a big picture with a title) is a cover
# without the gun's name in the text: this many firearm words in the first pages (a crypto whitepaper has none)
DOCUMENTS_FIREARM_HITS_MIN = 6
DOCUMENTS_TEXT_PAGES = 12

# ---- effort.py ----
EFFORT_DEFAULT_COUNT = 60  # the effort of the normal run (12 queries)
EFFORT_CEILING_COUNT = 1000  # counts above this (and Max) search as hard as it
EFFORT_MAX_QUERIES_CEILING = 36
EFFORT_DEEP_QUERIES_CEILING = 60

# ---- eta.py ----
ETA_HISTORY_MAX = 12

# ---- expand.py ----
EXPAND_EXPAND_PAGES = 12  # source pages expanded per run
EXPAND_PER_DOMAIN = 2  # ... at most this many from one site, so one forum cannot use the whole budget
EXPAND_THREAD_PAGES = 3  # pages followed per forum thread (the first one included)
EXPAND_BUDGET_SECONDS = 90.0  # time spent fetching pages; the rest of the pages are skipped
EXPAND_MAX_NEW = 150  # candidates per run
EXPAND_WAYBACK_MAX = 15  # dead links retried through the Web Archive per run
EXPAND_PAGE_BYTES = 1_500_000  # forum pages are long
EXPAND_MAX_PAGE_WORKERS = 8  # sites read at the same time; one site is always read by one worker, one request at a time, with its delay

# ---- expand_page.py ----
EXPAND_PAGE_PER_PAGE = 60  # candidates taken from one page

# ---- extra_sites.py ----
EXTRA_SITES_MAX_PER_RUN = 8  # extra sites read in one run (each costs a search page and a few item pages at one request per second)

# ---- game_ui.py ----
GAME_UI_BUDGET_SECONDS = 40.0
GAME_UI_MIN_SIGNS = 2

# ---- guard.py ----
GUARD_PAGE_BYTES = 400 * 1024  # default cap per page
GUARD_GAME_HITS = 2  # game / render words in the title, description and headings (one stray "3D models" is fine)
GUARD_BODY_HITS = 3  # airsoft words in the page body (outside title/description/headings) that trip it
GUARD_MAX_CRAWL_DELAY = 30.0  # seconds; longer Crawl-delay values are shortened to this (Royal Armouries asks 20)
GUARD_PAGES_PER_SITE = 20  # pages a run may read from one site: a Crawl-delay x this must fit the site's share of the time budget

# ---- hijack_archive.py ----
HIJACK_ARCHIVE_MIN_NAME = 5  # shorter names ("m1", "ak") would match half the pages
HIJACK_ARCHIVE_MAX_PICTURES = 60  # per run

# ---- imagesafe.py ----
IMAGESAFE_MAX_PIXELS = 100_000_000
IMAGESAFE_MAX_BYTES = 60_000_000
IMAGESAFE_JOB_SECONDS = 30
IMAGESAFE_JPEG_QUALITY = 95
IMAGESAFE_WORKERS = 3

# ---- launch.py ----
LAUNCH_DUPLICATE_SECONDS = 60.0  # the same board is never opened twice within this time (one launch per run)

# ---- learned.py ----
LEARNED_DECAY = 0.9  # every stored score is multiplied by this on each run
LEARNED_BLEND = 0.5  # weight of the new observation when a domain was already known
LEARNED_CONFIDENCE = 0.6  # n kept images -> confidence 1 - CONFIDENCE**n (1 image = 0.4, 3 = 0.78)
LEARNED_DROP_BELOW = 0.05  # entries that decayed below this are forgotten
LEARNED_USE_MIN = 0.38  # needed before a learned domain is queried: one image never (unless ~perfect),
LEARNED_PER_REGION = 3  # at most this many learned domains per region
LEARNED_MAX_PAGES = 3  # sample pages remembered per domain for the guard (guard.py)

# ---- magazines.py ----
MAGAZINES_SCALE = 100.0
MAGAZINES_MIN_REVOLVER_PICTURES = 3

# ---- makers.py ----
MAKERS_SHORT_CODE = 3  # an alias this short (letters) needs a model after it

# ---- museums.py ----
MUSEUMS_FULL_SIDE = 4000  # the largest size the museum serves

# ---- notices.py ----
NOTICES_LARGE_BOARD = 120  # a board size above this (or Max) gets the large-board warning

# ---- ocr_games.py ----
OCR_GAMES_MAX_READ = 25  # pictures read per run: the most render-like first
# and no more than this much time (about a second per picture; the AK-74 check spent 165 s reading 40 pictures for nothing)
OCR_GAMES_BUDGET_SECONDS = 25.0

# ---- orientation.py ----
ORIENTATION_MAX_SIDE = 320  # the picture is looked at at this long side (attachment outlines)
ORIENTATION_MIN_FILL = 0.03  # silhouette area / picture area
ORIENTATION_MAX_FILL = 0.75
ORIENTATION_BORDER_STD = 15.0  # the border colour may vary this much (a plain background)
ORIENTATION_MIRROR_BELOW = 1.2  # a picture the plain score reads this clearly needs no second look; weaker ones are read mirrored too
# (0.26, A10) below this the direction is not stated: the picture goes after Left and Right as "Side (direction unclear)"
ORIENTATION_MIN_DIRECTION = 0.5

# ---- origin.py ----
ORIGIN_MAX_NGRAM = 6  # longest run of query words tried against the table

# ---- origin_pick.py ----
ORIGIN_PICK_MAX_CHOICES = 4

# ---- origin_pop.py ----
ORIGIN_POP_MIN_LEAD = 8  # articles the best-known gun must have at least
ORIGIN_POP_FACTOR = 3  # ... and times the runner-up's
ORIGIN_POP_ALIAS_NAMES = 12  # the first names of an entry that count (as in tools/audit_table.py)

# ---- origin_rules.py ----
ORIGIN_RULES_TYPO_MIN = 0.8  # similarity for repairing a typo in a word of the query
ORIGIN_RULES_MIN_MAKER_LABELS = 3  # a word that starts at least this many labels is a maker word (glock, colt, walther, heckler ...)

# ---- originals.py ----
# the waiting one site may cost this step (its Crawl-delay x pages): forum.guns.ru asks 30 s a page, so only 4 of its pages are followed
ORIGINALS_HOST_SECONDS = 120.0
ORIGINALS_TOTAL_SECONDS = 300.0  # the whole step stops asking for pages after this long
ORIGINALS_PAGE_BYTES = 512 * 1024  # enough to reach <head>, small enough to be polite

# ---- pacing.py ----
PACING_LIMIT = 10  # search weights per hour
PACING_WINDOW = 3600.0
PACING_DEEP_WEIGHT = 3

# ---- patents.py ----
PATENTS_MAX_PATENTS = 8  # patents per board
PATENTS_MAX_SHEETS = 4  # drawing sheets per patent (the first ones show the whole gun)
PATENTS_MIN_SIDE = 600  # a drawing sheet is smaller than a photo: the usual 1200 px floor does not apply

# ---- pipeline_end.py ----
# (0.26.1) fewer full-size pictures than this on the board: the sharp 800-1199 px ones stay (ranked below), and the finish block says so
PIPELINE_END_FEW_FULL_SIZE = 30

# ---- precheck.py ----
# (2026-11-16, the user) one day, not 30: a verdict from a day of blocked engines must not stay
PRECHECK_CACHE_DAYS = 1
PRECHECK_MIN_PICTURES = 5  # fewer readable pictures than this: no verdict (the run goes on as for any unknown name)
PRECHECK_GUN_SHARE_MIN = 0.30
PRECHECK_SAMPLE = 12
PRECHECK_THUMB_BYTES = 300 * 1024
PRECHECK_MIN_VOTES = 3
PRECHECK_MAJORITY = 0.5
# of the judged pictures: this many look like attachments and the name is an attachment search, not "no gun found"
PRECHECK_ATTACHMENT_SHARE_MIN = 0.4

# ---- providers.builtin.py ----
BUILTIN_ENGINE_DELAY = 2.0  # seconds between two requests to the same engine
BUILTIN_RETRY_PAUSE = 20.0  # seconds before the one retry of a dropped connection
BUILTIN_MIN_RELEVANT = 0.1  # share of the first results that must mention a query word, else the answer counts as unrelated
# an engine that returned nothing at all for its first queries of a run is left out for the rest of it (R24: Startpage gave 0 results in ~30
# requests)
BUILTIN_EMPTY_AFTER = 4
# unrelated answers IN A ROW before an engine is called blocked (one odd answer, e.g. to a condition query, is not)
BUILTIN_UNRELATED_LIMIT = 2

# ---- providers.combined.py ----
COMBINED_FAILS_ALLOWED = 2  # answers in a row that may fail before SearXNG is left out for the rest of the run

# ---- query_yield.py ----
QUERY_YIELD_DECAY = 0.85  # what an earlier run still counts per new run
QUERY_YIELD_MIN_RUNS = 3  # planned in at least this many (decayed) runs before a pattern may be judged
QUERY_YIELD_DEAD_BELOW = 0.2  # board pictures per query
QUERY_YIELD_STRONG_ABOVE = 2.0
QUERY_YIELD_EXPLORE_EVERY = 4  # every 4th run asks the left-out patterns again

# ---- recover.py ----
RECOVER_MAX_LOOKUPS = 8  # Yandex pages per run
RECOVER_YANDEX_DELAY = 3.0
RECOVER_MAX_BIGGER = 10  # VK pictures per run that get a bigger copy from the results page
RECOVER_BIGGER_MIN_SIDE = 1200  # the copy must be at least this big on its long side (the floor of the board) ...
RECOVER_BIGGER_RATIO = 1.5  # ... and at least this many times the pixels of the VK picture

# ---- regions.py ----
REGIONS_DETAIL_SHARE = 0.30  # of the budget, at least one query when there is room
REGIONS_HIGH_SITE_SHARE = 0.25  # at most this share of the remaining budget goes to the user's top sites
REGIONS_HOME_SHARE = 0.25  # of the regional budget for the gun's home-country region (regions.toml home_share)

# ---- regions_seeds.py ----
REGIONS_SEEDS_MAX_GLOBAL_SEEDS = 2  # museum seeds searched per run: the first one always, the others rotate with the gun
# seeds that only an engine can reach (no search page of their own) cost queries and gave no pictures at 12: only from this budget
REGIONS_SEEDS_DEEP_QUERIES = 24

# ---- rivals.py ----
RIVALS_MAX_RIVALS = 28
RIVALS_SHORT_KEY = 6  # letters and digits: "ks 23", "ks23", "ks 23m"

# ---- runctl.py ----
# seconds a run may take before the optional rest is dropped (0.21.2: Max too: the whole run is limited to about 20 minutes)
RUNCTL_NORMAL_BUDGET = 20 * 60
RUNCTL_LONG_BUDGET = 45 * 60  # the Deeper search only
# seconds of connection errors with nothing answered before the system is asked whether the connection is gone (0.28)
RUNCTL_OFFLINE_AFTER = 10.0
RUNCTL_OFFLINE_AT_START = 3.0  # ... when nothing has been answered yet in this run
RUNCTL_SITE_WAIT_SHARE = 0.4  # one site may use at most this share of the budget in polite waiting
RUNCTL_SAY_EVERY = 20.0  # seconds before the same site's wait is announced again
RUNCTL_ANNOUNCE_AFTER = 3.0  # waits shorter than this are not announced

# ---- saved_pages.py ----
SAVED_PAGES_MAX_PER_PAGE = 600  # a saved page may be a whole gallery

# ---- searxng_check.py ----
SEARXNG_CHECK_TOOL_TIMEOUT = 8.0  # seconds a docker / podman call may take
SEARXNG_CHECK_PROBE_TIMEOUT = 6.0

# ---- site_index.py ----
SITE_INDEX_MAX_ROWS = 4

# ---- site_misses.py ----
SITE_MISSES_MUTE_AFTER = 2
# (2026-11-16, the user) one day, not 14: a thin search must not cost every gun a site for two weeks
SITE_MISSES_MUTE_DAYS = 1

# ---- sites.py ----
SITES_UNLISTED = 0.5
# a site the user's runs learned and the checks of tools/promote_learned.py passed (data/known_sites.json): ranked a little above an unknown
# site, below the sites of the user's own list
SITES_KNOWN = 0.6
SITES_MAINSTREAM = 0.15

# ---- sorter.py ----
SORTER_BLUR_HALF = 500.0  # blur value that counts as "half detail" (untuned)

# ---- spam.py ----
SPAM_BLOCK_POINTS = 2

# ---- subject_clip.py ----
SUBJECT_CLIP_SCALE = 100.0  # CLIP's logit scale

# ---- suggest.py ----
SUGGEST_MAX_LINES = 10
SUGGEST_MAX_VERSIONS = 6
SUGGEST_NAMES_PER_ENTRY = 40  # the names of an entry that are indexed (labels, aliases, versions)
SUGGEST_TYPO_MIN = 0.8
SUGGEST_TYPO_MAX = 2

# ---- supervised.py ----
SUPERVISED_STOP_GRACE = 60  # seconds a worker gets after Stop to hand back what it has; the picture-check processes are ended at once
SUPERVISED_MAX_CRASHES = 2  # restarts after a confirmed crash: the second crash is what poisons a picture, the third worker skips it

# ---- synonyms.py ----
SYNONYMS_MAX_ADDED = 24  # per gun

# ---- title_card.py ----
TITLE_CARD_MAX_READ = 40
TITLE_CARD_BUDGET_SECONDS = 30.0
TITLE_CARD_MIN_BOX_HEIGHT = 0.07  # of the picture's height
TITLE_CARD_MIN_LETTER_COLOUR = 0.55  # saturation x brightness of the strongest eighth of the box's pixels

# ---- updates.py ----
UPDATES_TIMEOUT = 5.0
UPDATES_MAX_BYTES = 8192

# ---- wikimedia.py ----
WIKIMEDIA_BACKOFF_HOURS = 3
WIKIMEDIA_HOUR_CAP = 240  # requests to *.wikimedia.org in a rolling hour, all runs together
WIKIMEDIA_MAX_RETRY_AFTER = 30.0  # a Retry-After longer than this is not waited for: Wikimedia is left alone instead
WIKIMEDIA_THUMB_WIDTH = 1920  # one of the widths Wikimedia lists (fullsize.WIKI_WIDTHS)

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
    # KEY=value lines; "#" comments and blank lines are skipped, matching quotes are removed (developer SearXNG option only: no keys, no
    # accounts)
    for line in text.splitlines():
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
