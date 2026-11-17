"""B6 / B7: Ukrainian bloc and detection; variant suffixes (SR-3M, MP7A1); a maker alone never borrows another model's names; K2 picker."""

from wrf import config, origin, origin_pick, origin_rules, regions, rivals


def test_ukrainian_letters_are_detected_but_plain_russian_is_not():
    assert origin.has_ukrainian("Малюк") is False  # no і ї є ґ: the table knows the name
    assert origin.has_ukrainian("Форт-12 їжак") and origin.has_ukrainian("ґанок")
    assert not origin.has_ukrainian("Калашников") and not origin.has_ukrainian("Glock 17")


def test_unknown_ukrainian_text_goes_to_the_ukrainian_bloc():
    got = origin.lookup("пістолет їжак")
    assert got.source == "cyrillic-uk" and got.country == "UA" and got.bloc == "ukrainian"
    assert origin.lookup("Форт-12").bloc == "ukrainian"
    assert origin.lookup("Fort-224").bloc == "ukrainian"


def test_the_ukrainian_bloc_has_its_own_split_with_ukrainian_first():
    routing = origin.load_regions()["routing"]["ukrainian"]
    assert dict(routing) == {"uk": 0.30, "ru": 0.30, "us": 0.20, "pl": 0.15, "cz": 0.05}
    assert abs(sum(w for _, w in routing) - 1.0) < 1e-9
    assert origin.bloc_for_country("UA", origin.load_regions()) == "ukrainian"
    assert regions.ENGINE_ROTATION["ukrainian"][0] is regions.GOOGLE


def test_variant_is_kept_in_the_local_names():
    sr = origin.lookup("SR-3M")
    assert sr.variant == "M" and sr.labels["ru"] == "СР-3М" and "SR-3M" in sr.labels["de"]
    mp = origin.lookup("MP7A1")
    assert mp.variant == "A1" and mp.labels["de"] == "HK MP7A1"


def test_a_name_the_table_has_as_its_own_label_is_not_a_variant():
    for typed in ("AK-74M", "SVDS", "Glock 43X", "SR-3", "AK-74", "Glock 17"):
        assert origin.lookup(typed).variant == "", typed


def test_cyrillic_labels_get_look_alike_letters():
    assert origin_rules.with_variant("СР-3", "M", "ru") == "СР-3М"  # Latin M -> Cyrillic М
    assert origin_rules.with_variant("АК-74", "M", "ru") == "АК-74М"
    assert origin_rules.with_variant("HK MP7", "A1", "de") == "HK MP7A1"
    assert origin_rules.with_variant("SR-3M Wichr", "M", "de") == "SR-3M Wichr"  # already there


def test_variant_suffix_only_extends_a_number_with_a_letter():
    entry = {"n": ["Heckler & Koch MP7", "MP7"]}
    assert origin_rules.variant_suffix(["mp7a", "1"], entry) == "A1"
    assert origin_rules.variant_suffix(["mp7"], entry) == ""
    assert origin_rules.variant_suffix(["mp74"], entry) == ""  # a digit continues the number: another model
    assert origin_rules.variant_suffix(["mp7x"], {"n": ["MP7", "MP7"]}) == "X"


def test_exact_variant_pictures_rank_above_base_gun_pictures():
    keys = {origin.normalise("SR-3M")}
    assert rivals.names_ours("Gyurza SR-3M in the museum", keys)
    assert not rivals.names_ours("SR-3 Vikhr compact assault rifle", keys)
    assert config.VARIANT_BONUS > 0


def test_a_maker_with_an_unknown_model_does_not_borrow_another_model():
    table = origin.bundled_table()
    assert table.find("Beretta 99") is None  # not Beretta 92
    got = origin.lookup("Beretta 99")
    assert got.source == "maker" and got.country == "IT" and not got.labels
    assert table.find("Glock 17 Gen 4")["n"][0] == "Glock 17"  # a known model with a generation word is still found
    assert table.find("Mossberg 590A1")["n"][0] == "Mossberg 590"


def test_digit_check_lets_letter_variants_through_only():
    entry = {"n": ["Glock 43"]}
    assert origin_rules.digits_explained(["glock", "43x"], entry)
    assert not origin_rules.digits_explained(["glock", "99"], entry)
    assert not origin_rules.digits_explained(["glock", "435"], entry)


def test_k2_alone_asks_and_daewoo_comes_first_but_k2c1_does_not_ask():
    picks = origin_pick.choices("K2")
    assert len(picks) >= 2 and picks[0].label.startswith("Daewoo") and picks[0].country == "KR"
    assert origin_pick.choices("K2C1") == []
    assert origin.lookup("K2C1").country == "KR"
    assert origin_pick.choices("K1")[0].label.startswith("Daewoo")


def test_korean_short_names_resolve_to_korea():
    for name in ("K1", "K1A", "K5", "K7", "K14", "K2", "K2C1"):
        assert origin.lookup(name).country == "KR", name


def test_makers_hand_notes_say_where_the_blank_gun_makers_were_checked():
    import json

    data = json.load(open(origin.TABLE_FILE.parent / "makers_hand.json", encoding="utf-8"))
    by = {m["name"]: m for m in data["makers"]}
    for name in ("Kuzey Arms", "Kimar", "Bruni"):
        assert "checked 2026-10-23 by web search" in by[name]["v"], name


def test_the_variant_bonus_puts_exact_variant_pictures_first():
    from wrf import config as cfg, sorter
    from wrf.models import Candidate, ImageRecord, Scores

    def rec(n, title):
        c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title=title)
        return ImageRecord(c, width=900, height=600, scores=Scores(right_gun=0.99, angle={"side": 0.8}))

    keys = {origin.normalise("SR-3M")}
    bonus = lambda r: cfg.VARIANT_BONUS if rivals.names_ours(rivals.candidate_text(r.candidate), keys) else 0.0  # noqa: E731
    items = [rec(1, "SR-3 Vikhr"), rec(2, "SR-3M Vikhr")]
    board = sorter.sort_records(items, cfg.SiteList(sites=[]), name_bonus=bonus)
    order = [r.candidate.image_url[-5:] for r in next(iter(board.values()))]
    assert order[0] == "2.jpg"


def test_a_rare_gun_picture_whose_title_names_it_is_placed_even_when_clip_does_not_know_the_gun():
    from wrf import config as cfg, sorter
    from wrf.models import Candidate, ImageRecord, Scores

    def rec(n, title, gun):
        c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title=title)
        return ImageRecord(c, width=900, height=600, scores=Scores(right_gun=gun, angle={"side": 0.8}))

    keys = {"fort 12", "форт 12"}
    named = lambda r: rivals.names_ours(rivals.candidate_text(r.candidate), keys)  # noqa: E731
    items = [rec(1, "Пистолет Форт-12Р", 0.003), rec(2, "Some other pistol", 0.05), rec(3, "Some other pistol", 0.99)]
    placed = {r.candidate.image_url[-5:] for sec in sorter.sort_records(items, cfg.SiteList(sites=[]), name_evidence=named).values() for r in sec}
    assert placed == {"1.jpg"}  # named: placed; unnamed: never on its gun score alone (2026-11-17, the Magpul FDP-9 run)
    placed = {r.candidate.image_url[-5:] for sec in sorter.sort_records(items, cfg.SiteList(sites=[])).values() for r in sec}
    assert placed == {"3.jpg"}  # a well known gun (no evidence rule): the normal bar


def _rec(n, title, gun=0.0, emb=None, **scores):
    from wrf.models import Candidate, ImageRecord, Scores

    c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title=title)
    r = ImageRecord(c, width=900, height=600, scores=Scores(right_gun=gun, angle={"side": 0.8}, **scores))
    r.embedding = emb
    return r


def test_title_named_pictures_skip_only_the_right_gun_score_not_the_other_filters():
    from wrf import config as cfg, sorter, stages
    from wrf.report import RunReport

    keys = {"fort 12", "форт 12"}
    named = lambda r: rivals.names_ours(rivals.candidate_text(r.candidate), keys)  # noqa: E731
    good = _rec(1, "Пистолет Форт-12Р", 0.003)
    not_gun = _rec(2, "Форт-12 котел", 0.003, unrelated=0.99)  # the gate: not about firearms
    unsafe = _rec(3, "Форт-12 фото", 0.003, unsafe=0.99)  # safety
    collage = _rec(4, "Форт-12 обзор", 0.003, collage=0.99)  # collage / infographic
    game = _rec(5, "Форт-12 в игре", 0.003, game=0.99)  # render / game look
    fake = _rec(6, "Форт-12 страйкбол", 0.003, fake=0.99)  # airsoft / replica look
    report = RunReport(gun="Fort-12", out_dir=__import__("pathlib").Path("."))
    kept = stages.image_filters([good, not_gun, unsafe, collage, game, fake], report, frozenset(), "pistol", "Fort-12")
    assert [r.candidate.title for r in kept] == ["Пистолет Форт-12Р"]  # every other filter still ran before the sorter's relaxed right-gun rule
    board = sorter.sort_records(kept, cfg.SiteList(sites=[]), name_evidence=named)
    assert sum(len(v) for v in board.values()) == 1


def test_unnamed_pictures_that_look_like_the_named_ones_are_added_for_a_rare_gun():
    import numpy as np

    from wrf import reference_match

    rng = np.random.default_rng(1)
    base = rng.normal(size=64)

    def unit(v):
        return (v / np.linalg.norm(v)).astype(np.float32)

    near = lambda: unit(base + rng.normal(scale=0.05, size=64))  # noqa: E731
    keys = {"fort 12"}
    named = lambda r: rivals.names_ours(rivals.candidate_text(r.candidate), keys)  # noqa: E731
    refs = [_rec(i, "Fort 12 pistol", emb=near()) for i in range(6)]
    similar = [_rec(10, "Травмат 9 мм", emb=near()), _rec(11, "Пистолет ТТ", emb=near())]
    other = [_rec(20, "Some revolver", emb=unit(rng.normal(size=64))), _rec(21, "No embedding", emb=None)]
    found, n_refs = reference_match.find_similar(refs + similar + other, named)
    assert n_refs == 6 and {r.candidate.title for r, _ in found} == {"Травмат 9 мм", "Пистолет ТТ"}
    extended = reference_match.extend(named, refs + similar + other)
    assert extended(similar[0]) and not extended(other[0]) and extended(refs[0])
    assert reference_match.extend(named, refs[:3] + similar) is named  # fewer than SIMILAR_SEEDS references: nothing is added
    assert reference_match.find_similar(refs + similar, named, limit=1)[0][0][0] in similar
