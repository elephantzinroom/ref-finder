"""Tests of sorting: views, orientation, ranking, magazines, attachments, the reference match.

Regrouped by subject in cleanup step B9 from the test files that were named after work rounds (batch 4 to 16, the hotfix rounds,
the add-ons round); the tests themselves are unchanged."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from PIL import Image
from wrf import (ar_style, attachments, blocklist, checks, config, documents, filters, gather, games, gun_type, magazines, origin, patents, plan_view, precheck, pur,
                 relevance, rivals, search_name, sorter, subject_clip)
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
import math
from wrf import config, orientation, paths, pur, pur_blocks, pur_columns, pur_notes, rivals, settings, sorter
from wrf.models import Candidate, ImageRecord, Placement
import os
import time
from datetime import datetime
from wrf import about, config, eta, filters, funnel, imagesafe, notices, origin, origin_pop, paths, runfiles, settings, sorter, suggest, ui_text
from wrf.models import Candidate, ImageRecord
import subprocess
from wrf import about, accessories, attachments, blocklist, config, fakes, games, notices, origin, rank_bonus, relevance, rivals, search_name, sorter, trusted, version
import httpx
from wrf import accessories, blocklist, checks, config, expand_page, fullsize, gun_type, orientation, origin, pipeline_end, poster, pur, pur_blocks, rivals, search_name, sorter, updates
from wrf.models import Candidate, ImageRecord, Placement, Scores
from wrf import attachments, blocklist, config, direct, origin, pipeline, plan_view, regions, regions_direct, search_name, site_misses
from wrf.providers.fixtures import FixturesProvider, fixture_scorer
from wrf.regions import Query
from wrf import blocklist, listings, reference_match, rivals, search_name
from wrf.models import Candidate
from wrf import blocklist, config, gather, rank_bonus, sorter, title_card

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_table  # noqa: E402


# ---- moved, unchanged, from the former tests/test_batch13.py ------------------------------------------------------------


def rec_b13(title="", page="https://site.example/p", image="https://img.example/a.jpg", domain="site.example", source="t", **scores):
    c = Candidate(image, page, domain, None, None, source, title=title)
    r = ImageRecord(c, width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_on_an_attachment_board_a_manual_page_needs_the_attachments_name_too():
    named = rec_b13("PSO-1 manual", source="pdf-diagram", attach="optic", attach_name="PSO-1")
    other = rec_b13("Окоп для стрельбы лежа", source="pdf-diagram")
    board = sorter.sort_records([named, other], config.SiteList(sites=[]), attachments_board=True)
    assert board["diagrams"] == [named] and other.placement is None
    plain = sorter.sort_records([rec_b13("Окоп", source="pdf-diagram")], config.SiteList(sites=[]))
    assert len(plain["diagrams"]) == 1  # a gun board still takes manual pages as before


def test_a_modern_ar15_search_ranks_the_military_look_down_and_a_vintage_search_the_modern_look():
    assert ar_style.want("AR-15") == "modern" and ar_style.want("Colt AR-15 SP1") == "vintage" and ar_style.want("AK-74") is None and ar_style.want("M16") is None
    old = rec_b13("x", vintage_style=0.9)
    new = rec_b13("y", vintage_style=0.1)
    old.embedding = new.embedding = np.zeros(4)
    assert ar_style.penalty(old, "modern") < 0 == ar_style.penalty(new, "modern")
    assert ar_style.penalty(new, "vintage") < 0 == ar_style.penalty(old, "vintage") and ar_style.penalty(old, None) == 0.0
    no_embedding = rec_b13("z", vintage_style=0.9)
    assert ar_style.penalty(no_embedding, "modern") == 0.0  # a picture the CLIP did not see is never judged


def test_the_right_gun_threshold_grows_with_the_board():
    assert sorter.right_gun_min_for(60) == config.RIGHT_GUN_MIN == sorter.right_gun_min_for(None) == sorter.right_gun_min_for(30)
    assert sorter.right_gun_min_for(260) == pytest.approx(config.RIGHT_GUN_MIN + 0.125) and sorter.right_gun_min_for(0) == pytest.approx(config.RIGHT_GUN_MIN + 0.25)
    weak = rec_b13("AR-15 lower", right_gun=0.4, angle={"side": 0.9})
    assert len(sorter.sort_records([weak], config.SiteList(sites=[]), right_gun_min=sorter.right_gun_min_for(60))["side"]) == 1
    assert weak.placement is not None
    gone = rec_b13("Barrett M82", right_gun=0.4, angle={"side": 0.9})
    assert sum(len(v) for v in sorter.sort_records([gone], config.SiteList(sites=[]), right_gun_min=sorter.right_gun_min_for(0)).values()) == 0


def test_accessories_and_wear_pictures_need_the_guns_name_on_their_page():
    named = lambda r: "mp5" in r.candidate.title.lower()  # noqa: E731
    acc = rec_b13("Random holster", accessory_forced=True, right_gun=0.9)
    acc_named = rec_b13("MP5 holster", accessory_forced=True, right_gun=0.9)
    board = sorter.sort_records([acc, acc_named], config.SiteList(sites=[]), named=named)
    assert board["accessories"] == [acc_named] and acc.placement is None


def test_a_magazine_of_this_gun_gets_its_own_section_after_disassembled_and_one_that_does_not_name_it_is_not_placed():
    assert sorter.SECTIONS.index("magazines") == sorter.SECTIONS.index("disassembled") + 1 and pur.SECTION_LABELS["magazines"].startswith("Magazines")
    named = lambda r: "g17" in r.candidate.title.lower()  # noqa: E731
    mine = rec_b13("Glock G17 magazine", magazine=0.95, right_gun=0.0)
    other = rec_b13("PMAG for AR-15", magazine=0.95, right_gun=0.0)
    board = sorter.sort_records([mine, other], config.SiteList(sites=[]), named=named)
    assert board["magazines"] == [mine] and other.placement is None
    low = rec_b13("Glock G17 side", magazine=0.2, right_gun=0.9, angle={"side": 0.9})
    assert sorter.sort_records([low], config.SiteList(sites=[]), named=named)["side"] == [low]


def test_magazine_scores_come_from_the_embeddings(monkeypatch):
    vectors = {id(magazines.MAGAZINE): np.array([1.0, 0, 0]), id(magazines.NOT_MAGAZINE): np.array([0, 1.0, 0])}
    monkeypatch.setattr(magazines, "_unit", lambda group: vectors[id(group)])
    mag, whole = rec_b13("a"), rec_b13("b")
    mag.embedding, whole.embedding = np.array([1.0, 0, 0], np.float32), np.array([0, 1.0, 0], np.float32)
    magazines.score([mag, whole, rec_b13("no embedding")])
    assert mag.scores.magazine > 0.99 and whole.scores.magazine < 0.01


# ---- moved, unchanged, from the former tests/test_batch14.py ------------------------------------------------------------


def test_clean_side_views_are_no_longer_pushed_to_other_angles():
    s = ImageRecord(Candidate("u", "p", "d", None, None, "t"), width=1600, height=1000).scores
    s.angle = {"side": 0.5, "three_quarter": 0.25, "front": 0.05}
    s.oblique = 0.8  # (0.65 was the old line)
    assert sorter.assign_section(s) == "side"
    s.oblique = 0.9
    assert sorter.assign_section(s) == "angles"
    assert config.STRAIGHT_MIN == 0.35 and config.OBLIQUE_MIN == 0.9


def test_the_old_wrong_convention_is_gone():
    text = open(orientation.__file__, encoding="utf-8").read()
    assert "muzzle RIGHT = the gun's RIGHT side" in text and "Muzzle left = the gun's RIGHT side" not in text


# ---- moved, unchanged, from the former tests/test_batch15.py ------------------------------------------------------------


def test_a_person_as_the_main_subject_never_lands_in_orthos():
    s = ImageRecord(Candidate("u", "p", "d", None, None, "t"), width=1600, height=1000).scores
    s.angle = {"front": 0.95, "side": 0.02, "three_quarter": 0.02}
    assert sorter.assign_section(s) == "orthos"
    s.main_person = 0.96  # a soldier firing the weapon
    assert sorter.assign_section(s) != "orthos" and config.ORTHO_PERSON_MAX == 0.9
    s.main_person = 0.82  # the highest of 37 real front views
    assert sorter.assign_section(s) == "orthos"


# ---- moved, unchanged, from the former tests/test_hotfix_0206.py ------------------------------------------------------------


def cand_h0206(title="", page="https://x.example/p", image="https://x.example/a.jpg", domain="x.example"):
    return Candidate(image, page, domain, None, None, "t", title=title)


def rec_h0206(title="", fake=0.0, game=0.0, **kw):
    r = ImageRecord(cand_h0206(title, **kw), width=1600, height=1000)
    r.scores.fake, r.scores.game = fake, game
    return r


def test_a_trusted_site_skips_the_toy_look_check_and_others_need_a_sure_score_or_the_page_text():
    sig = rec_h0206("SIG516 Patrol", fake=0.9, domain="sigsauer.com", page="https://sigsauer.com/p", image="https://sigsauer.com/a.jpg")
    other = rec_h0206("SIG516 review", fake=0.9)
    sure = rec_h0206("SIG516", fake=0.98)
    toy = rec_h0206("SIG516 airsoft replica", fake=0.86)
    real, dropped = fakes.split_fakes([sig, other, sure, toy])
    assert real == [sig, other] and dropped == [sure, toy]
    assert sig.scores.look_soft == 0.0 and other.scores.look_soft == 0.9  # kept: the look is marked, the picture ranks lower
    assert rank_bonus.make(None, None, "SIG516")(other) == -config.LOOK_PENALTY and rank_bonus.make(None, None, "SIG516")(sig) == 0.0


def test_bayonets_knives_holsters_and_slings_are_accessories_and_parts_named_in_the_title_are_not_side_views():
    for title in ("Mosin Nagant M91/30 bayonet", "Штык-нож АК-74", "Bajonett K98", "Cold Steel knife", "Glock 17 holster", "PPSh-41 leather sling"):
        r = rec_h0206(title)
        accessories.split([r])
        assert r.scores.accessory_forced, title
    with_bayonet = rec_h0206("Mosin rifle with bayonet")
    accessories.split([with_bayonet])
    assert not with_bayonet.scores.accessory_forced  # the rifle is the subject
    holster = rec_h0206("Glock 17 holster")
    accessories.split([holster])
    holster.scores.disassembled = 0.99
    assert sorter.decide(holster.scores)[0] == "accessories"  # never Disassembled
    part = rec_h0206("AR-15 handguard M-LOK")
    accessories.split([part])
    part.scores.angle = {"side": 0.9}
    part.scores.oblique = 0.1
    assert part.scores.part_named and sorter.decide(part.scores)[0] == "closeups"
    whole = rec_h0206("AR-15 rifle with drum magazine")
    accessories.split([whole])
    assert not whole.scores.part_named


# ---- moved, unchanged, from the former tests/test_hotfix_0211.py ------------------------------------------------------------


def cand_h0211(title="", img="https://x.example/a.jpg", page="https://x.example/p", alt=""):
    return Candidate(img, page, "x.example", None, None, "t", title=title, alt=alt)


def _angled():
    return Scores(right_gun=0.9, angle={"side": 0.2, "three_quarter": 0.7}, oblique=0.2)


def test_a_whole_gun_is_not_an_accessory_picture():
    s = Scores(accessory=0.975, right_gun=0.3, whole_gun=0.9)
    assert accessories.whole_gun(s) and not accessories.is_accessory(ImageRecord(cand_h0211("M1911A1 lot"), scores=s))
    s2 = Scores(accessory=0.975, right_gun=0.3, whole_gun=0.1)
    assert accessories.is_accessory(ImageRecord(cand_h0211("holster"), scores=s2))


def test_boxes_labels_and_presentation_cases_are_accessory_words():
    assert accessories.text_hit(cand_h0211("Colt 1911 presentation case with spare grips")) and accessories.text_hit(cand_h0211("Colt MK IV Series 70 factory box label"))


def test_a_profile_the_side_model_reads_clearly_goes_to_side_even_when_the_old_prompts_say_three_quarter():
    s = _angled()
    assert sorter.assign_section(s) == "angles"
    s.side_read, s.side_score = True, 1.4
    assert sorter.assign_section(s) == "side"
    s.side_score = 0.6
    assert sorter.assign_section(s) == "angles"
    s.side_score, s.oblique = 1.4, 0.95
    assert sorter.assign_section(s) == "angles"  # clearly oblique stays Other angles


def test_the_sorter_reads_the_side_model_only_for_pictures_that_would_be_angles(monkeypatch, tmp_path):
    f = tmp_path / "a.png"
    Image.new("RGB", (40, 30), "white").save(f)
    angled = ImageRecord(cand_h0211("x"), path=f, scores=_angled())
    plain = ImageRecord(cand_h0211("y"), path=f, scores=Scores(right_gun=0.9, angle={"side": 0.9}))
    calls = []
    monkeypatch.setattr(orientation, "scores_for", lambda paths: calls.append(len(paths)) or [1.5] * len(paths))
    assert sorter.read_sides([angled, plain], (), False, config.RIGHT_GUN_MIN) == 1 and calls == [1]
    assert angled.scores.side_read and angled.scores.side_score == 1.5 and not plain.scores.side_read


def test_every_section_is_grouped_by_direction_without_a_heading(monkeypatch):
    scores = iter([-0.9, 0.9, -0.8, 0.8, -0.9, 0.7, 0.9, -0.9, 0.8])
    monkeypatch.setattr(orientation, "scores_for", lambda paths: [next(scores) for _ in paths])
    board = {}
    for sec in ("side", "angles", "closeups"):
        recs = []
        for i in range(3):
            r = ImageRecord(cand_h0211(f"{sec}{i}"), path=Path("x.png"))
            r.placement = Placement(sec, i + 1)
            recs.append(r)
        board[sec] = recs
    pipeline_end.orient_board(board, (), False)
    for sec, recs in board.items():
        labels = [r.scores.orient for r in recs]
        assert labels == sorted(labels, key=orientation.LABELS.index) and "left" in labels and "right" in labels, sec
        if sec != "side":
            assert not any(pur_blocks.sub_tag(sec, r)[1] for r in recs), sec  # (a heading only in Side)


def test_wording_of_the_headings_the_board_tip_and_about():
    from wrf import about, notices

    assert orientation.TEXT["left"] == "Left side" and orientation.TEXT["right"] == "Right side"
    assert "in PureRef" not in notices.BOARD_TIP and notices.BOARD_TIP.startswith("Tip: select any picture") and "in PureRef" in notices.PUREREF_TIP
    html = about.about_html()
    assert "Guide" not in html and "Coming later" not in html and "⚠" not in html and "always check references" not in html


def test_a_gun_with_few_pictures_keeps_the_base_right_gun_minimum_even_at_max():
    assert sorter.right_gun_min_for(60) == config.RIGHT_GUN_MIN and sorter.right_gun_min_for(1000) == config.RIGHT_GUN_MIN + 0.25


# ---- moved, unchanged, from the former tests/test_hotfix_r18b.py ------------------------------------------------------------


def test_a_model_code_never_turns_a_gun_into_an_attachment():
    for typed in ("m4", "g33", "ak-74", "glock 17", "g3", "mp5", "gen 2", "spas-12", "kar98k"):
        assert attachments.find(typed) is None, typed
    codes = attachments._model_codes()
    assert codes and all(len(c) >= 4 and c.split()[0] not in attachments._CODE_NOT_A_MODEL for c in codes)
    table = origin.bundled_table()
    assert not any(table.by_name.get(c) for c in codes)


# ---- moved, unchanged, from the former tests/test_addons_vz.py ------------------------------------------------------------


def cand_vz(title="", page="https://x.example/p/1", image="https://x.example/i.jpg", host="x.example"):
    return Candidate(image, page, host, None, None, "t", title=title)


def _shot(title, person=0.0, closeup=0.0, bright=0.6, whole=0.2):
    from wrf.models import ImageRecord

    r = ImageRecord(cand_vz(title, f"https://x.example/{title}"))
    r.scores.main_person, r.scores.closeup, r.scores.brightness, r.scores.whole_gun = person, closeup, bright, whole
    return r


def test_the_reference_match_never_adds_a_search_page():
    import numpy as np

    from wrf.models import ImageRecord

    def rec(title, page, v):
        r = ImageRecord(cand_vz(title, page))
        r.embedding = np.array(v, dtype="float32")
        return r

    named = [rec(f"RShG-2 {i}", f"https://a.example/{i}", [1.0, 0.0]) for i in range(5)]
    like = rec("Some photo", "https://b.example/thread/1", [1.0, 0.0])
    shop = rec("Поиск ... СтрайкАрт", "https://air-wars.ru/search/?q=x", [1.0, 0.0])
    found, refs = reference_match.find_similar(named + [like, shop], lambda r: r.candidate.title.startswith("RShG"), seeds=3, minimum=0.9, limit=10)
    assert refs == 5 and [r for r, _ in found] == [like]


def test_a_bare_model_code_names_an_attachment_only_with_its_maker_or_a_word_of_its_type():
    from wrf import attachments
    from wrf.models import ImageRecord

    entry = next(e for e in attachments.table().entries if e.get("q") == "A069")
    recs = {t: ImageRecord(cand_vz(t)) for t in ("Sven PS-320 speakers", "PS-320 UV dryer", "Valday PS-320 sight", "PS-320 scope review", "Валдай ПС-320 прицел", "Jupiter Optics Valday PS-320")}
    attachments.tag(list(recs.values()), [entry])
    tagged = {t for t, r in recs.items() if r.scores.attach}
    assert tagged == {"Valday PS-320 sight", "PS-320 scope review", "Валдай ПС-320 прицел", "Jupiter Optics Valday PS-320"}


def test_soldiers_using_the_gun_are_never_disassembled_and_a_commons_category_can_lift_a_field_strip():
    import httpx

    from wrf import api_sources, config, disassembled, sorter
    from wrf.models import ImageRecord, Scores

    action = Scores(taken_apart=0.81, main_person=0.99, whole_gun=0.35, right_gun=0.56)  # the FAMAS in a doorway (Commons 13th MEU trains with GIGN)
    assert sorter.assign_section(action) != "disassembled"
    assert sorter.assign_section(Scores(disassembled=0.95, main_person=0.99)) != "disassembled"
    assert sorter.assign_section(Scores(taken_apart=0.85, main_person=0.1, right_gun=0.6)) == "disassembled"  # a real field strip still is

    def answer(request):
        q = dict(request.url.params)
        if q.get("list") == "categorymembers":
            return httpx.Response(200, json={"query": {"categorymembers": [{"ns": 6, "title": "File:M9_DM-ST-86-07450.jpg"}]}})
        return httpx.Response(200, json={"query": {"pages": {"1": {"title": "File:M9_DM-ST-86-07450.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/x/M9.jpg", "width": 2820, "height": 1900, "mime": "image/jpeg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:M9.jpg", "extmetadata": {}}]}}}})

    api = api_sources.Api(httpx.MockTransport(answer), 0)
    titles = api_sources.commons_files(api, "Category:Beretta M9 disassembled", depth=0)
    cands = api_sources.commons_candidates(api, titles)
    assert "disassembled" in cands[0].title
    strip = ImageRecord(cands[0])
    strip.scores.disassembled = 0.578  # CLIP: somewhat taken apart
    assert disassembled.apply_text([strip]) == 1 and strip.scores.disassembled >= config.DISASSEMBLED_MIN
    whole = ImageRecord(cands[0])
    whole.scores.disassembled = 0.2  # a whole gun in a category of that name: not lifted
    assert disassembled.apply_text([whole]) == 0


def test_action_shots_go_to_the_extra_folder_with_the_filter_on_and_to_the_end_of_other_angles_with_it_off():
    from wrf import action_shots

    def board():
        return {"side": [_shot("side", 0.0)], "angles": [_shot("angle1"), _shot("angle2")], "disassembled": [_shot("soldiers", person=0.9)]}

    b = board()
    action_shots.mark([r for sec in b.values() for r in sec])
    out, extra = action_shots.place(b, allowed=False)  # filter ON
    assert [r.candidate.title for r in out["side"]] == ["side"] and not out["disassembled"] and [r.candidate.title for r in extra["angles"]] == ["soldiers"]
    b = board()
    action_shots.mark([r for sec in b.values() for r in sec])
    out, extra = action_shots.place(b, allowed=True)  # filter OFF
    assert [r.candidate.title for r in out["angles"]] == ["angle1", "angle2", "soldiers"] and not extra  # (the END of Other angles; not in Side, Orthos or Disassembled)
    assert [r.candidate.title for r in out["side"]] == ["side"] and not out["disassembled"]


def test_a_dark_action_shot_goes_to_the_extra_folder_even_with_the_filter_off_and_a_close_up_in_hands_is_not_one():
    from wrf import action_shots

    dark, held = _shot("dark", person=0.9, bright=0.1), _shot("hands", person=0.6, closeup=0.9)
    plain = _shot("plain", person=0.1)
    assert action_shots.mark([dark, held, plain]) == 1 and dark.scores.dark and not held.scores.action and not plain.scores.action
    out, extra = action_shots.place({"angles": [plain, dark, held]}, allowed=True)
    assert [r.candidate.title for r in out["angles"]] == ["plain", "hands"] and [r.candidate.title for r in extra["angles"]] == ["dark"]


def test_on_a_launcher_board_only_pictures_that_name_the_ammunition_are_magazines_and_a_tube_stays_a_gun_picture():
    import numpy as np

    from wrf import sorter
    from wrf.config import SiteList
    from wrf.models import ImageRecord

    def rec(title):
        r = ImageRecord(cand_vz(title))
        r.embedding = np.ones(4, dtype="float32")
        r.scores.right_gun, r.scores.magazine, r.scores.whole_gun = 0.9, 0.95, 0.0
        return r

    named = lambda r: "rshg" in (r.candidate.title or "").lower()  # noqa: E731
    ammo = lambda r: "rocket" in (r.candidate.title or "").lower()  # noqa: E731
    tube, rocket = rec("RShG-2 tube deactivated"), rec("RShG-2 rocket inert round")
    board = sorter.sort_records([tube, rocket], SiteList([]), named=named, ammo_named=ammo, ammo_strict=True)
    assert rocket in board.get("magazines", []) and tube not in board.get("magazines", []) and any(tube in v for v in board.values())


def test_action_shots_commons_only_flag_both_ways(monkeypatch):
    from wrf import action_shots, source_flags

    def board():
        a, c = _shot("web", person=0.9), _shot("commons", person=0.9)
        c.candidate.provider = "commons-api"
        return {"side": [_shot("side")], "angles": [a, c]}

    assert source_flags.enabled("action_shots_commons_only") is False  # default OFF
    b = board()
    action_shots.mark([r for s in b.values() for r in s])
    assert action_shots.drop_not_commons(b) == 1
    assert [r.candidate.title for r in b["angles"]] == ["commons"] and [r.candidate.title for r in b["side"]] == ["side"]
    monkeypatch.setenv("WRF_FLAGS", "action_shots_commons_only")
    assert source_flags.enabled("action_shots_commons_only") is True


# ---- moved, unchanged, from the former tests/test_r7b.py ------------------------------------------------------------


def rec_r7b(title="", domain="site.example", page="https://site.example/p", image="https://img.example/a.jpg", source="t", **scores):
    r = ImageRecord(Candidate(image, page, domain, None, None, source, title=title), width=1600, height=1000)
    for k, v in scores.items():
        setattr(r.scores, k, v)
    return r


def test_a_thumbnail_with_big_coloured_overlay_letters_ranks_lower_but_stays():
    yellow = [(10, 10, 600, 200, "CZ 75 SP-01", 0.9)]
    engraved = [(10, 10, 600, 200, "CZ 75 COMPACT", 0.9)]
    small = [(10, 10, 100, 30, "uploaded", 0.9)]
    assert title_card.coloured_text_share(yellow, 400, 800, lambda b: 0.8) > 0.1
    assert title_card.coloured_text_share(engraved, 400, 800, lambda b: 0.1) == 0.0  # grey engraving on the gun is not a title
    assert title_card.coloured_text_share(small, 400, 800, lambda b: 0.9) == 0.0 and title_card.coloured_text_share(yellow, 400, 800, lambda b: 0.8) >= config.TITLE_CARD_MIN
    thumb = rec_r7b("review", domain="youtube.com", image="https://i.ytimg.com/a.jpg")
    thumb.path = Path("x.jpg")
    photo = rec_r7b("photo")
    photo.path = Path("y.jpg")
    asked = []
    title_card.score([thumb, photo], read=lambda p: asked.append(p) or 0.2)
    assert asked == [Path("x.jpg")] and thumb.scores.title_card == 0.2 and photo.scores.title_card == 0.0  # only thumbnails are read
    assert title_card.penalty(thumb) == -config.TITLE_CARD_PENALTY and title_card.penalty(photo) == 0.0


def test_movie_props_rank_low_unless_a_film_is_searched():
    prop = rec_r7b("File:AK-74 in film.jpg", domain="imfdb.org")
    photo = rec_r7b("AK-74", domain="ak-info.ru")
    bonus = rank_bonus.make(None, None, "AK-74")
    assert bonus(prop) == -config.PROP_PENALTY and bonus(photo) == 0.0
    assert rank_bonus.make(None, None, "AK-74 movie")(prop) == 0.0 and rank_bonus.asks_for_film("Rambo film AK-47") and not rank_bonus.asks_for_film("Glock 17")


def test_wear_needs_a_close_view_of_the_finish_not_just_an_old_gun():
    assert sorter.assign_section(rec_r7b(worn=0.97, closeup=0.1, angle={"side": 0.9}).scores) == "side"  # a whole old rifle in a museum
    assert sorter.assign_section(rec_r7b(worn=0.97, closeup=0.4).scores) == "wear"
    assert sorter.assign_section(rec_r7b(worn=0.97, closeup=0.2).scores, ("rust",)) != "closeups"  # (a condition search decides by the asked condition, not here)
