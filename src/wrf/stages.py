"""Pipeline stages that run more than once: the image-layer filters and the page-expansion pass."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from wrf import (launchers, listings, magazines, subject_clip, documents_clip, accessories, blocklist, game_ui, gun_type, ocr_games, relevance, trace, checks, config, dedupe, disassembled, documents, download, expand, failures, fakes, fullsize, games, guard, layout,
                 museums, rivals, safety)
from wrf import source_flags
from wrf import cache as cache_
from wrf import recover
from wrf.config import SiteList
from wrf.models import ImageRecord
from wrf.sites import candidate_is_mainstream


def image_filters(scored: list[ImageRecord], report, off: frozenset[str], own_type: str | None = None, gun: str = "", keys: set[str] | None = None,
                  att_type: str | None = None) -> list[ImageRecord]:
    """Graphic content, collages, game/render look, airsoft look. Counters add up across calls."""
    # (0.28.6) pages of a document are not photos: no graphic, collage, game-screen or look checks, only the drawing detection they came
    # through
    pages = [r for r in scored if r.candidate.source in ("pdf-diagram", "pdf-photo")]
    if pages:
        return image_filters([r for r in scored if r not in pages], report, off, own_type, gun, keys, att_type) + pages
    scored, flagged = safety.split_unsafe(scored)
    trace.current().drop(flagged, "safety", "graphic content (injury / gore / nudity / blood)")
    if "graphic" in off:  # user's choice: keep them (and their files)
        report.graphic_kept += len(flagged)
        scored = scored + flagged
    else:
        safety.discard_files(flagged)  # never keep flagged images on disk
        report.unsafe += len(flagged)
        remember(report, [(r, "graphic") for r in flagged])
    # (early: the whole-gun score is read by the type and accessory filters below, and the debug report snapshot shows it)
    subject_clip.score(scored)
    relevance.pair_scores(scored, gun, small_arms=own_type is not None, att_type=att_type)
    game_ui.ui_scores(scored, gun)  # (before the debug report takes its snapshot of the scores)
    trace.current().scores(scored)  # the debug report gets the gate scores of every picture, including the ones dropped below
    held: list = []
    entering = len(scored)
    # electronics, appliances, clothing, medals ...: never on a board
    scored, unrelated_ = relevance.split(scored, keys, ambiguous=bool(getattr(report, "ambiguous", "")), held=held)
    look_cfg = relevance.look_settings()
    look_at = float(look_cfg.get("ambiguous_drop_at" if getattr(report, "ambiguous", "") else "drop_at", 0.9)) if look_cfg.get("enabled") else 2.0
    report.look_seen += entering
    # (0.28.8) dropped because they do not look like a weapon
    report.look_dropped += sum(1 for r in unrelated_ if r.scores.everyday >= look_at)
    report.look_held += len(held)
    if held:
        trace.current().log(f"weapon-look gate held back {len(held)} pictures (more than {look_cfg.get('valve_share')} of those that passed the name checks would have gone: ranked lower instead)")
    trace.current().drop_each([(r, (f"does not look like a weapon (everyday {r.scores.everyday:.2f})" if r.scores.everyday >= look_at else f"unrelated {r.scores.unrelated:.2f} (mean) / {r.scores.unrelated_max:.2f} (single prompt)")) for r in unrelated_], "gate")
    report.unrelated += len(unrelated_)
    _log(report, "unrelated", unrelated_)
    remember(report, [(r, "unrelated") for r in unrelated_])
    # (0.26, A9: grenade / rocket words are a launcher's own subject)  # medals, swords, grenades, uniforms ...: not gun accessories,
    # dropped in both modes
    scored, militaria_ = accessories.drop_militaria(scored) if launchers.find(gun) is None else (scored, [])
    report.militaria += len(militaria_)
    trace.current().drop(militaria_, "accessory", "general militaria (not a gun accessory)")
    _log(report, "militaria", militaria_)
    remember(report, [(r, "unrelated") for r in militaria_])
    # a clearly different TYPE (rifle on a pistol board); never by model
    scored, other_type_ = gun_type.split(scored, own_type, gun, named=(lambda r: rivals.names_ours(rivals.candidate_text(r.candidate), keys)) if keys else None)
    trace.current().drop(other_type_, "type", f"clearly another gun type than {own_type}")
    report.other_type += len(other_type_)
    _log(report, "other_type", other_type_)
    remember(report, [(r, "other_type") for r in other_type_])
    scored, accessories_ = accessories.split(scored)
    if "accessories" not in off:
        trace.current().drop(accessories_, "accessory", "gun accessory (filter on)")
    if "accessories" in off:  # user's choice: they stay and go to the last section
        report.accessories_kept += len(accessories_)
        scored = scored + accessories_
    else:
        report.accessories_dropped += len(accessories_)
        _log(report, "accessory", accessories_)
        remember(report, [(r, "accessory") for r in accessories_])
    scored, collages = layout.split_collages(scored)
    trace.current().drop(collages, "collage", "collage / infographic / text-heavy")
    report.collages += len(collages)
    remember(report, [(r, "collage") for r in collages])
    scored, games_ = games.split_games(scored)
    t_ocr = time.monotonic()
    scored, ocr_ = ocr_games.split(scored)  # a render whose logo bar names a game or studio
    report.game_ocr += len(ocr_)
    # an inventory / stats screen without a game name: 2+ UI signs in its text
    scored, ui_ = game_ui.split(scored, attachment=att_type is not None)
    report.game_ui += len(ui_)
    report.timing_detail["clip: reading text in pictures"] = report.timing_detail.get("clip: reading text in pictures", 0.0) + time.monotonic() - t_ocr
    _log(report, "game_ui", ui_)
    remember(report, [(r, "game") for r in ui_])
    trace.current().drop_each([(r, f"game inventory / stats screen read in the picture: {r.scores.ui_signs}") for r in ui_], "game")
    _log(report, "game_ocr", ocr_)
    remember(report, [(r, "game") for r in ocr_])
    trace.current().drop_each([(r, f"game title read in the picture: {r.scores.game_text}") for r in ocr_], "game")
    trace.current().drop(games_, "game", "video game / render look (image)")
    report.game_image += len(games_)
    remember(report, [(r, "game") for r in games_])
    scored, fakes_ = fakes.split_fakes(scored)
    trace.current().drop(fakes_, "airsoft", "airsoft / toy look (image)")
    report.fake_image += len(fakes_)
    remember(report, [(r, "fake") for r in fakes_])
    _log(report, "fake", fakes_)
    scored, gone = subject_clip.split(scored)
    for why, recs in gone.items():
        trace.current().drop(recs, "gate", f"{why} (subject_clip)")
        setattr(report, f"{'people' if why == 'person' else why}_dropped", getattr(report, f"{'people' if why == 'person' else why}_dropped") + len(recs))
        remember(report, [(r, "unrelated") for r in recs])
    return drop_text_pages(scored, report)


def drop_text_pages(scored: list[ImageRecord], report) -> list[ImageRecord]:
    """(0.28.8) A manual page that is a PICTURE from a website goes through the same drawing detection as a PDF page: of the pictures that would go to Diagrams (drawing / scanned-page look)
    only real drawings, exploded views and parts tables stay; a page of text is dropped. Needs the real scorer (CLIP) and files."""
    from wrf import config, documents_clip

    cand = [r for r in scored if r.path is not None and r.scores.drawing >= config.DRAWING_MIN and r.candidate.source not in ("pdf-diagram", "pdf-photo", "patent")]
    if not cand or not getattr(report, "real_scorer", False):
        return scored
    probs = documents_clip.drawing_probability([Path(r.path) for r in cand])
    text = [r for r, p in zip(cand, probs) if p < config.DRAWING_PAGE_MIN]
    if not text:
        return scored
    trace.current().drop(text, "gate", "a page of text, not a drawing (the PDF page rule applied to a picture from a website)")
    report.text_pages_dropped = getattr(report, "text_pages_dropped", 0) + len(text)
    _log(report, "text_page", text)
    remember(report, [(r, "unrelated") for r in text])
    gone = {id(r) for r in text}
    return [r for r in scored if id(r) not in gone]


def remember(report, items: list[tuple[ImageRecord, str]]) -> None:
    """Note pictures rejected for a reason that is about the picture alone (cache.py keeps them in a small index for the next run)."""
    for rec, reason in items:
        for url in {rec.candidate.image_url, rec.candidate.original_url}:
            if url:
                report.rejected[download.cache_key(url)] = reason


def _log(report, rule: str, records: list[ImageRecord]) -> None:
    """Remember the dropped pictures (file, title, page) so a run can be checked by eye; the files stay in the cache until the end of the run."""
    for r in records:
        if len(report.drop_log) < 400:
            report.drop_log.append((rule, str(r.path or ""), r.candidate.title[:60], r.candidate.page_url or "", round(r.scores.rival, 2)))


def consensus(scored: list[ImageRecord], report, gun: str, keys: set[str]) -> list[ImageRecord]:
    """The wrong-gun check for the one place wrong guns come from: pictures found by PAGE EXPANSION on pages whose title / address does not
    name the gun (a forum profile feed, a shop's other listings). On the SPAS-12 check 30 of 31 wrong pictures were of this kind, and
    judging every picture this way dropped good AK-74 parts, field-strips and drawings, so pictures found by a search query and pictures
    whose own text names the gun are never judged. A judged picture is dropped when
      - it looks clearly more like a gun of ANOTHER type than like ours (CLIP rival margin; close-ups and field-strips excepted), or
      - it is unlike the pictures whose text names the gun (mean cosine of its 3 nearest named neighbours < CLUSTER_MIN; needs at least
        CLUSTER_SEEDS named pictures, otherwise this part is skipped)."""
    if gun == "gun" or not keys or not config.GUN_RULES:
        return scored
    named = [rivals.names_ours(rivals.candidate_text(r.candidate), keys) for r in scored]
    seeds = [r for r, n in zip(scored, named) if n and r.embedding is not None and r.scores.right_gun >= config.RIGHT_GUN_MIN]
    bank = np.stack([r.embedding for r in seeds]) if len(seeds) >= config.CLUSTER_SEEDS else None
    kept, rival_lost, cluster_lost = [], [], []
    unspecific = []
    for r, n in zip(scored, named):
        if n or r.scores.attach or r.embedding is None or r.candidate.source != "expand":
            kept.append(r)
        # 0.24.1: a search page, a category page or a Pinterest pin that names no gun of ours
        elif listings.unspecific_page(r.candidate, keys):
            unspecific.append(r)
        elif (r.scores.rival < config.RIVAL_MARGIN_MIN and r.scores.closeup < config.CLOSEUP_MIN
              and r.scores.disassembled < config.DISASSEMBLED_MIN):
            rival_lost.append(r)
        elif bank is not None and float(np.sort(bank @ r.embedding)[::-1][:3].mean()) < config.CLUSTER_MIN:
            cluster_lost.append(r)
        else:
            kept.append(r)
    cluster_lost += unspecific
    report.rival_lost += len(rival_lost)
    report.cluster_lost += len(cluster_lost)
    _log(report, "rival", rival_lost)
    _log(report, "cluster", cluster_lost)
    trace.current().drop(rival_lost, "consensus", "looks like another gun (rival margin)")
    trace.current().drop(cluster_lost, "consensus", "unlike the pictures that name the gun (cluster)")
    return kept


def expand_pass(
    scored: list[ImageRecord],
    board: dict[str, list[ImageRecord]],
    *,
    gun: str,
    sites: SiteList,
    bl: blocklist.Blocklist,
    off: frozenset[str],
    report,
    images_dir: Path,
    score_fn: Callable[[list[ImageRecord], str], list[ImageRecord]],
    fetch: guard.Fetch,
    known_urls: set[str],
    out_dir: Path | None = None,
    effort=None,
    yandex=None,
    extra_pdfs: list[str] | None = None,
    pre_pdfs: list | None = None,
    docs_only: bool = False,
    download_kwargs: dict | None = None,
    progress: Callable[[str], None] = lambda msg: None,
    keys: set[str] | None = None,
    att_type: str | None = None,
    check_values: dict | None = None,
) -> list[ImageRecord]:
    """Dig into the source pages of the best images; return `scored` plus what they added.

    New pictures are filtered, downloaded, checked, de-duplicated against everything already
    scored, scored, and put through the same image filters. Counters on `report` add up.
    """
    names = (lambda rec: rivals.names_ours(rivals.candidate_text(rec.candidate), keys)) if keys else None
    pages = [] if docs_only else expand.choose_pages(board, sites, bl, named=names, **({"limit": effort.expand_pages, "per_domain": effort.per_domain} if effort else {}))
    if not pages and not extra_pdfs and not pre_pdfs:
        return scored
    t0 = time.monotonic()

    def detail(name: str) -> None:  # seconds spent inside this pass, shown after the stage times in the summary
        nonlocal t0
        now = time.monotonic()
        report.timing_detail[name] = report.timing_detail.get(name, 0.0) + now - t0
        t0 = now

    progress(f"expanding {len(pages)} source pages")
    pdf_urls: list[str] = list(extra_pdfs or [])  # PDFs linked from saved pages come first
    pdf_sources: dict[str, str] = {}
    stats: dict = {}
    report.expanded_pages, found = expand.collect(pages, fetch, bl, pdfs=pdf_urls, pdf_sources=pdf_sources, stats=stats, **({"max_new": effort.max_new, "thread_pages": effort.thread_pages, "budget": effort.budget} if effort else {})) if pages else (0, [])
    detail("expansion: read pages")
    report.expand_skipped += stats.get("skipped", 0)  # pictures inside related / recommended / sidebar blocks, not collected
    # (0.28.6) pictures of expanded pages pass the same banned-words / airsoft / game / stock checks as engine results
    from wrf import picture_checks

    cands = [c for c in picture_checks.run("expansion_found", found, picture_checks.context_for("expansion_found", gun=gun, bl=bl, report=report))
             if c.image_url not in known_urls]  # known bigger versions first (museums, full-size rules)
    from wrf import pipeline as _pipeline  # the same per-site cap as the first download (imported here: pipeline imports this module)

    cands, _ = _pipeline.cap_per_host(cands, _pipeline.host_cap_for(report.board_size), only=lambda c: _pipeline.low_value(c, sites))
    cands, report.skipped_known_expand = cache_.skip_known(cands, images_dir, off)
    # a page titled "Franchi Spas 15" is not a SPAS-12 page; a category page found by expansion names no gun either
    cands = picture_checks.run("expansion_download", cands, picture_checks.context_for("expansion_download", gun=gun, bl=bl, report=report, **(check_values or {})))
    kwargs = download_kwargs or {}
    polite = {k: v for k, v in kwargs.items() if k in ("delay", "transport")}
    kept: list[ImageRecord] = []
    if cands:
        progress(f"downloading {len(cands)} images from expanded pages")
        results = download.fetch_all(cands, images_dir, **{"floor": checks.floor_for(off), **kwargs})  # the size peek here too
        repaired = recover.recover(results, images_dir, yandex, **polite)
        records = download.to_records(results) + repaired
        # (C1, approved 2026-11-13) the file-safety step of the main search for these pictures too: opened in the helper process, refused
        # when not a real or a safe
        # picture, and re-saved as a clean copy (no camera data, no location) unless the user switched that off
        from wrf import imagesafe, runctl

        try:
            records, refused, _ = imagesafe.vet_records(records, clean="clean" not in off)
        except Exception:  # Stop ended the check processes: pictures not checked yet are not used (as in pipeline_get.download_and_check)
            if not runctl.current().cancelled:
                raise
            records, refused = [], []
        report.unsafe_files += len(refused)
        trace.current().drop_each([(r, f"file check: {why}") for r, why in refused], "size")
        # stopped after their first bytes: under the floor
        remember(report, [(ImageRecord(r.candidate), "small") for r in results if r.small])
        report.failed += failures.drop_recovered(failures.from_results(results), repaired)
        kept, dropped_ = checks.basic(records, checks.floor_for(off), keep_blurry="blurry" in off)
        remember(report, [(d.record, d.reason) for d in dropped_ if d.reason in ("small", "blurry", "broken")])
    detail("expansion: download + checks")
    diagrams: list[ImageRecord] = []
    if (pdf_urls or pre_pdfs) and out_dir is not None:
        progress(f"reading {min(len(pdf_urls), documents.MAX_PDFS) + len(pre_pdfs or [])} PDF documents")
        pdfs = [*(pre_pdfs or []), *documents.download_pdfs(pdf_urls, out_dir, limit=documents.MAX_SAVED_PDFS if extra_pdfs else documents.MAX_PDFS, **polite)]
        # (0.26.1) a known manual address that is GONE (404 / 410), on a site that has not blocked us: its newest Wayback capture
        if source_flags.enabled("archive_docs") and not att_type:
            from wrf import archive_docs, cooldown

            for dead in archive_docs.dead_known({u: s for u, s in documents.FAILED.items() if u in pdf_urls}, set(report.skipped_sites or {}), set(cooldown.active())):
                copy = archive_docs.wayback_copy(dead)
                if copy:
                    documents.VIA[copy] = "wayback"
                    documents.RIGHTS[copy] = f"copy of {dead} from the Wayback Machine (the original page's rights apply)"
                    got = documents.download_pdfs([copy], out_dir, limit=1, **polite)
                    pdfs += got
                    report.archive_wayback += len(got)
        report.pdfs = len(pdfs)
        judge = documents_clip.drawing_probability if getattr(report, "real_scorer", False) else None
        manuals: list[documents.Manual] = []
        for cand, path in documents.candidates_from(pdfs, images_dir, pdf_sources, manuals, judge, rivals.naming_keys(gun) if gun != "gun" else None, strict=att_type is not None or not getattr(report, "name_known", True)):
            rec = ImageRecord(candidate=cand, path=path)
            (diagrams if cand.source == "pdf-diagram" else kept).append(rec)
        photos = [r for r in kept if r.candidate.source == "pdf-photo"]
        checked, _ = checks.basic(photos, checks.floor_for(off), keep_blurry="blurry" in off)
        kept = [r for r in kept if r.candidate.source != "pdf-photo"] + checked
        diagrams, _ = checks.basic(diagrams, keep_blurry=True)
        report.diagram_pages = len(diagrams)
        report.manuals += manuals
    detail("expansion: PDFs")
    report.expanded_added = len(kept)
    older = scored
    fresh: list[ImageRecord] = []
    if kept:
        unique, dup_map = dedupe.collapse(
            scored + kept, is_mainstream=lambda r: candidate_is_mainstream(r.candidate, sites),
            is_open=lambda r: museums.is_open(r.candidate),
        )
        report.duplicates += len(dup_map)
        winners = {id(r) for r in unique}
        fresh = [r for r in kept if id(r) in winners]
        older = [r for r in scored if id(r) in winners]
    detail("expansion: dedupe")
    scored_new = score_fn(fresh, gun) if fresh else []
    trace.current().scores(scored_new)
    disassembled.apply_text(scored_new)
    magazines.score(scored_new, launcher=launchers.find(gun) is not None)  # R39
    new = image_filters(scored_new, report, off, rivals.gun_type(gun) if gun != "gun" else None, gun, keys, att_type)
    detail("expansion: CLIP")
    return older + new + diagrams
