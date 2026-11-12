"""What one run did, in numbers (filled by pipeline.run, read by the CLI, window and funnel)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RunReport:
    gun: str
    out_dir: Path
    queries: int = 0
    bloc: str = ""  # eastern | western | both (internal routing)
    archive_docs: list = field(default_factory=list)  # (0.26.1, add-on AA) [(title, address, rights)] of the Internet Archive documents offered to the PDF stage
    archive_wayback: int = 0  # PDFs of known dead addresses read from the Wayback Machine
    small_auto: int = 0  # (0.26.1) sharp 800-1199 px pictures added on their own because fewer than 30 full-size ones were found (the small-pictures filter is on)
    not_listed: str = ""  # (0.26, A5) the typed name is in none of the app's lists: the finish message says so (with the closest names)
    origin_source: str = ""  # table | alias | maker | cyrillic | default
    origin_note: str = ""  # "from maker Canik (TR)" when the maker, not the gun, decided the origin
    queries_by_region: dict[str, int] = field(default_factory=dict)
    found: int = 0  # unique candidates the search returned (including extras)
    skipped_small: int = 0  # reported too small, never downloaded
    candidates: int = 0  # sent to download
    downloaded: int = 0
    download_failed: int = 0
    wikimedia_slowed: bool = False  # (0.28) Wikimedia asked us to slow down: its pictures were skipped this time
    offline: bool = False  # (0.28) the internet connection was lost during the run
    offline_percent: int | None = None  # ... at about this point of the run
    name_gated: int = 0  # (0.28) results dropped before download because their title / address cannot be about the typed (unknown, ordinary-word or short-numbered) name
    not_fetched: int = 0  # (0.28) pictures not fetched because the run was stopped (not a download failure)
    dropped: dict[str, int] = field(default_factory=dict)  # checks reason -> count
    upgrade_tried: int = 0  # originals fetched from source pages
    upgraded: int = 0  # of those, big enough and sharp enough to use
    duplicates: int = 0
    wrong_gun: int = 0
    expanded_pages: int = 0  # source pages dug into (page expansion)
    expanded_added: int = 0  # new pictures from those pages that passed the quality checks
    expanded_kept: int = 0  # of those, on the board or in the extra folder at the end
    priority_credits: int = 0  # images credited to a priority photographer (Commons file page)
    board_originals: int = 0  # board images taken from a full-size rule or a source page (not a thumbnail)
    manuals: list = field(default_factory=list)  # documents.Manual: every source PDF of the run (saved into "Diagrams & manuals", listed in manuals.html)
    corrected_name: str = ""  # the typed name with a typo repaired (origin lookup): what was really searched for
    hijacked: dict = field(default_factory=dict)  # seed / learned domains found hijacked (spam) this release: {domain: reason}; never queried (seedcheck.py)
    index_sites: list = field(default_factory=list)  # sites whose offline name index gave pictures this run (site_index.py: C&Rsenal, Prague Ranger)
    direct_seeds: list = field(default_factory=list)  # seeds read on their own search page this run (regions.toml `direct`)
    attach_tagged: int = 0  # pictures whose text names an attachment of the board (attachments.py)
    similar_added: int = 0  # rare gun: pictures added because they look like the named ones (reference_match.py)
    named_pictures: int = 0  # pictures (after the quality filters) whose title / address names the gun; fewer than config.NAMED_ENOUGH = only named pictures are placed
    name_known: bool = True  # the name is in the origin table or the alias list; an unknown name needs name evidence or a high gun score (sorter)
    real_scorer: bool = False  # the real CLIP scorer ran (not a test double): optional CLIP judges (PDF pages) are used
    manuals_html: object = None  # Path of manuals.html when the run saved manuals
    pdfs: int = 0  # linked PDF documents downloaded to <output>/documents
    diagram_pages: int = 0  # drawing pages rendered from them (section Diagrams and manuals)
    yandex_copies: int = 0  # unreachable images recovered from Yandex's cached copy
    engine_health: dict = field(default_factory=dict)  # engine -> 'ok (...)' / 'skipped for this run: ...' (built-in search)
    host_capped: int = 0  # pictures left out because one image host already had its share (pipeline.cap_per_host)
    conditions: tuple = ()  # wear conditions found in the query (condition.py)
    wear_labels: dict = field(default_factory=dict)  # pictures per condition in the wear section
    rejected: dict = field(default_factory=dict)  # url hash -> reason, for pictures rejected for a reason about the picture alone (cache.py)
    skipped_known: int = 0  # candidates not downloaded: rejected in an earlier run for a reason that still applies
    skipped_known_expand: int = 0
    cache_cleanup: dict = field(default_factory=dict)  # {removed, freed_bytes, kept} of the clean-up at the end of the run
    cache_mb: float = 0.0  # size of the cache folder after the clean-up
    failed: list = field(default_factory=list)  # failures.Failure: pictures that could not be downloaded (failed_downloads.txt)
    failed_path: object = None  # Path of failed_downloads.txt
    drop_log: list = field(default_factory=list)  # (rule, file, title, page, rival margin) of pictures dropped by the wrong-gun rules, for checking by eye
    listing_pages: int = 0  # dropped before download: a category / listing page whose title names no gun (listings.py)
    other_gun: int = 0  # dropped before download: title / address names a different gun, not ours (rivals.drop_other_gun)
    unsafe_files: int = 0  # R27: files refused by the type / size / pixel checks
    home: tuple = ("", [])  # (the gun's country code, the seed domains of its home region)
    native_share: tuple = (0, 0, "")  # (pictures from home-country sites, all pictures, the country) of the board (native.py)
    api_sources: dict = field(default_factory=dict)  # {source tag: pictures} of the keyless APIs (api_sources.py)
    yield_notes: dict = field(default_factory=dict)  # {"left_out": [patterns], "strong": [patterns]} (query_yield.apply)
    planned_patterns: dict = field(default_factory=dict)  # {pattern: queries planned}
    yield_path: object = None
    partial: bool = False  # a stage failed and the board was built from what had been done (pipeline._run)
    right_gun_min: float = 0.0  # the right-gun minimum the sorter really used (sorter.right_gun_min_for); the debug report prints it
    slow_sites: list = field(default_factory=list)  # [(host, seconds waited)] of the sites this run waited for longest (runctl.slowest)
    posters_cut: int = 0  # C&Rsenal posters cut into their views (poster.py)
    worker_used: bool = True  # R27: False = no worker process could be started, the pictures were opened in the program itself
    pdf_link_only: bool = False  # R27: PDF manuals are linked in the documents page, not copied next to the board
    stem: str | None = None  # file name stem of this run (runfiles.py): <gun>_<date>
    patents_html: Path | None = None  # patents.html: the log page of the patents on the board (R4)
    sides_read: int = 0  # pictures of a gun board that got a side (Right / Left side rows, pipeline_end.orient_board)
    page_capped: int = 0  # pictures beyond config.MAX_PER_PAGE of one page: ranked after all others, NOT removed (gather.cap_per_page)
    people_dropped: int = 0  # a person is the subject and no gun is visible (subject_clip.py)
    suggestive_dropped: int = 0  # glamour / swimwear / lingerie shots (always dropped)
    illustration_dropped: int = 0  # anime / cartoon / painting / AI-art look that is not a technical drawing
    site_other: int = 0  # results of a site: query whose page is on another site and does not name the gun, dropped when gathered (gather.gather); counted in `found`
    site_unnamed: int = 0  # ... whose page is on the asked site but does not name the gun (an auction's other lots), dropped when gathered
    rival_lost: int = 0  # dropped: looks clearly more like a gun of another type (CLIP rival margin)
    cluster_lost: int = 0  # dropped: text does not name the gun and the picture is unlike the ones that do (stages.consensus)
    other_type: int = 0  # a clearly different gun TYPE (pistol / rifle / SMG / shotgun) than the searched gun's (gun_type.py)
    action_extra: int = 0  # action shots (people using the gun, action_shots.py) that went to the extra folder
    repro_extra: int = 0  # reproductions of an antique gun that went to the extra folder (repro.py)
    action_dropped: int = 0  # action shots removed by the flag action_shots_commons_only (not from a Commons category)
    game_ocr: int = 0  # renders dropped because the text read in the picture names a game or studio (ocr_games.py)
    game_ui: int = 0  # dropped: text read in the picture has 2+ game-UI signs (ammo counter, +N upgrade, stat words, category header; game_ui.py)
    militaria: int = 0  # general militaria (medals, swords, grenades, helmets, uniforms ...), never an accessory (accessories.py)
    unrelated: int = 0  # electronics, appliances, clothing, medals, other militaria ... removed by the universal gate (relevance.py)
    accessories_dropped: int = 0  # pouches, holsters, bayonets, slings ... removed by the accessories filter (accessories.py)
    accessories_kept: int = 0  # ... or kept in the last section because the filter is off
    expand_skipped: int = 0  # pictures on expanded pages that sat in related / recommended / sidebar blocks (not collected)
    timing_detail: dict = field(default_factory=dict)  # seconds of sub-steps inside a stage
    stopped_early: str = ""  # why the run ended before it was done: "stopped by the user" / "time budget used up" (runctl.py)
    skipped_sites: dict = field(default_factory=dict)  # host -> why nothing more was asked from it in this run (did not answer / long wait)
    timings: dict = field(default_factory=dict)  # seconds per stage: search, download, originals, checks, clip, expansion, export
    engines_unavailable: bool = False  # every built-in search engine was blocked this run
    direct_sites: list = field(default_factory=list)  # sites searched on their own search pages instead (direct.py)
    deep: bool = False  # the Deeper search was on
    hijack_copies: int = 0  # pictures taken from Web Archive copies of a hijacked domain (hijack_archive.py)
    archive_gallery: int = 0  # files of gated sites taken from the shipped Web Archive index (archive_index.py)
    saved_pages: int = 0  # pages from the user's saved_pages folder / --page used for this run
    wayback: int = 0  # dead image links recovered from the Web Archive
    filters_off: list = field(default_factory=list)  # filters the user switched off for this run
    graphic_kept: int = 0  # graphic images kept on purpose (graphic filter off)
    blurry_kept: int = 0  # blurry images kept on purpose (blurry filter off), ranked last
    peek_small: int = 0  # pictures stopped after their first bytes because the header said they were under the size floor (download.py size peek)
    early_skipped: int = 0  # pictures not fetched because enough good ones had arrived (early stop)
    ambiguous: str = ""  # (0.28.8) the topic the name is ALSO used for (cable, car, phone ...), found by the title test or the collision list; "" for a normal name
    ambiguous_strict: bool = False  # every title must hold a weapon word, a maker or the local name (a name found ambiguous by its titles, or a strict collision)
    ambiguous_suffix: str = ""  # the gun-type words added to every query of such a name ("grenade launcher")
    text_pages_dropped: int = 0  # (0.28.8) manual pages that were pictures of text, not drawings
    ambiguity_dropped: int = 0  # (0.28.8) titles dropped by the ambiguous-name rule
    look_seen: int = 0  # pictures the weapon-look gate judged
    look_dropped: int = 0  # ... dropped because they do not look like a weapon
    look_held: int = 0  # ... kept by the safety valve (ranked lower)
    variant_named: tuple = (0, 0)  # (0.28.7) a version was typed: (pictures naming it that passed every check, of them on the board)
    manuals_saved: int = 0  # (0.28.6) documents really saved (and listed in documents.html): the one manual count of the window, the summary and the page
    patents_only: bool = False  # (0.28) a "Patents only" run: no image search, no photo board
    patent_note: str = ""  # the patent-drawings step in one line (patents.drawing_records); empty when the option is off
    small_kept: int = 0  # pictures of 800-1199 px on the board (small-pictures filter off), ranked below the full-size ones
    unsafe: int = 0  # removed by the content filter (blood, gore, injury, nudity)
    collages: int = 0  # dropped: collages, infographics, multi-gun comparisons, text-heavy
    blocked_stock: int = 0  # stock photo sites and watermark/preview URLs (never downloaded)
    not_gun: int = 0  # electronics / appliance words or part numbers in the title or address (name collisions), never downloaded
    blocked_games: int = 0  # video game / 3D render sites and words (never downloaded)
    blocked_text: int = 0  # airsoft/replica/toy/prop by title, URL or domain (never downloaded)
    game_image: int = 0  # video game / 3D render look, dropped by the image layer
    fake_image: int = 0  # airsoft/toy look, dropped by the image layer
    learned_queries: int = 0  # queries aimed at domains learned from earlier runs (T15)
    board_size: int | None = None  # images allowed on the board (None = no limit)
    board_cut: int = 0  # good images beyond the board size, saved in the extra folder
    funnel: list = field(default_factory=list)  # funnel.Step list, found -> on the board
    learned_domains: int = 0  # domains remembered after this run
    learned_blocked: dict = field(default_factory=dict)  # domain -> why the guard blocked it this run
    sections: dict[str, int] = field(default_factory=dict)
    section_sizes: dict[str, tuple[int, int, int]] = field(default_factory=dict)  # min, median, max long side
    pur_path: Path | None = None  # PureRef board, if it could be written
    pur_error: str | None = None  # why not (folders + CSV are still there)

    @property
    def placed(self) -> int:
        return sum(self.sections.values())
