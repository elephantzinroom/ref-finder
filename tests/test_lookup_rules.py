"""B4 / B5: the origin lookup does not match generic words, repairs typos, respects the maker, and unknown names never pad a board."""

from wrf import blocklist, config, origin, origin_rules, sorter
from wrf.models import Candidate, ImageRecord, Scores
from wrf.report import RunReport
from wrf.ui_text import summary


def test_a_generic_match_does_not_explain_a_distinctive_word():
    got = origin.lookup("kolibro model 2")
    assert got.source == "table" and got.country == "AT" and got.corrected == "kolibri model 2"  # the typo is repaired first: the Pfannl Kolibri
    assert "Pfannl" in (got.manufacturer or "")
    assert origin.lookup("zxqwvr model 2").source == "default"  # nothing like it: unknown, NOT Walther "Model 2"
    assert origin.lookup("Walther Model 2").country == "DE" and origin.lookup("model 2").source == "table"  # the whole query being the generic name is fine
    assert origin.lookup("glokc 17").corrected == "glock 17" and origin.lookup("glokc 17").country == "AT"


def test_the_kolibri_pistol_is_found_under_its_names():
    for name in ["Kolibri", "2.7mm Kolibri", "Pfannl Kolibri", "Kolibri pistol", "3mm Kolibri", "2 mm Kolibri"]:
        got = origin.lookup(name)
        assert got.source == "table" and got.country == "AT" and got.wikidata_id == "Q222891", name


def test_a_maker_in_the_query_must_agree_with_the_entry():
    table = origin.bundled_table()
    rest = ["hk"]
    glock28 = next(e for e in table.entries if e["n"][0] == "Glock 28")
    assert not origin_rules.maker_ok(table, glock28, rest)  # "HK" is not Glock
    assert origin_rules.maker_ok(table, glock28, ["glock"]) and origin_rules.maker_ok(table, glock28, ["random"])
    assert origin.lookup("Tula AK-74").country in ("SU", "RU")  # a maker word the entry does not know of is not a conflict unless it names another maker


def test_a_unique_label_prefix_is_a_match_and_two_guns_sharing_it_are_not():
    table = origin.bundled_table()
    assert table.find("ash 12")["n"][0] == "ASh-12.7"
    first_words = {}
    for i, e in enumerate(table.entries):
        parts = origin.normalise(e["n"][0]).split()
        if len(parts) >= 3:
            first_words.setdefault(" ".join(parts[:2]), set()).add(i)
    shared = next(k for k, v in first_words.items() if len(v) >= 2 and k not in table.by_name)
    assert origin_rules.prefix_match(table, shared.split()) is None


def test_toys_models_and_scale_ratios_are_blocked_but_rifling_twists_are_not():
    bl = blocklist.load()

    def reason(title):
        return blocklist.check(Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", None, None, "t", title=title), bl)

    for title in ["LEGO Kolibri gun", "Revell 1:35 Tiger tank model kit", "Diorama with Kolibri pistol", "Игрушка пистолет Колибри", "Spielzeug Pistole", "scale model 1:72 helicopter", "Tamiya 1/48 kit"]:
        assert reason(title) in (blocklist.NOT_GUN, blocklist.AIRSOFT_TEXT), title  # (some toy words were already in the airsoft / toy list)
    for title in ["Pfannl Kolibri 2.7 mm pistol", "AR-15 barrel 1:7 twist", "Remington 700 1:12 twist", "Kolibri miniature pistol museum"]:
        assert reason(title) is None, title


def test_unknown_names_never_pad_the_board_with_weak_pictures():
    def rec(n, gun, title="x"):
        c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title=title)
        return ImageRecord(c, width=900, height=600, scores=Scores(right_gun=gun, angle={"side": 0.8}))

    from wrf import rivals

    keys = {"zorblax"}
    evidence = lambda r: rivals.names_ours(rivals.candidate_text(r.candidate), keys)  # noqa: E731
    items = [rec(1, 0.4), rec(2, 0.4, "The Zorblax pistol"), rec(3, 0.99), rec(4, 0.9)]
    board = sorter.sort_records(items, config.SiteList(sites=[]), name_evidence=evidence)
    kept = {r.candidate.image_url[-5:] for sec in board.values() for r in sec}
    # only the named one (2026-11-17, the user's Magpul FDP-9 run: the maker's word in the name made CLIP score every Magpul sight and
    # stock above 0.97, so "near certain" pictures were 10 of the 25 on the board)
    assert kept == {"2.jpg"}
    board = sorter.sort_records([rec(5, 0.4)], config.SiteList(sites=[]))  # a known gun: the normal bar
    assert sum(len(v) for v in board.values()) == 1


def test_the_summary_says_how_many_confident_matches_were_found():
    r = RunReport(gun="kolibro model 2", out_dir=__import__("pathlib").Path("."), sections={"side": 3}, board_size=60, corrected_name="kolibri model 2")
    text = summary(r)
    assert "Only 3 confident matches found for kolibro model 2" in text and "kolibri model 2" in text


def test_a_gun_the_web_has_few_named_pictures_of_gets_only_named_pictures():
    from wrf import rivals

    def rec(title):
        c = Candidate("https://a.example/" + str(abs(hash(title))) + ".jpg", "https://a.example/p", "a.example", 900, 600, "t", title=title)
        return ImageRecord(c, width=900, height=600, scores=Scores(right_gun=0.8))

    few = [rec("Pfannl Kolibri pistol")] * 3 + [rec("S&W Victory revolver")] * 5
    report = RunReport(gun="Kolibri", out_dir=__import__("pathlib").Path("."))
    named = rivals.evidence_filter(few, "Kolibri", report)
    assert report.named_pictures == 3 and named is not None
    assert named(few[0]) and not named(few[-1])
    plenty = [rec(f"Glock 17 Gen {n} photo") for n in range(config.NAMED_ENOUGH)] + [rec("Some other page")]
    assert rivals.evidence_filter(plenty, "Glock 17", None) is None  # well covered: the normal rules
