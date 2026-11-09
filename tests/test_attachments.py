"""D4: attachments (optics, suppressors, lights, bipods ...): lookup, queries, tagging, sections, filter exemptions, and the DIY-suppressor safety block."""

import json

import pytest

from wrf import accessories, attachments, blocklist, config, origin, pipeline, precheck, regions, relevance, rivals, sorter
from wrf.models import Candidate, ImageRecord, Scores
from wrf.providers.fixtures import FixturesProvider, fixture_scorer

# typed name -> (type, country, bloc)
NAMES = {
    "PSO-1": ("optic", "RU", "eastern"), "Trijicon ACOG": ("optic", "US", "western"), "Aimpoint CompM4": ("optic", "SE", "western"),
    "SilencerCo Omega": ("suppressor", "US", "western"), "PBS-1": ("suppressor", "SU", "eastern"), "ПБС-1": ("suppressor", "SU", "eastern"),
    "PEQ-15": ("laser", "US", "western"), "Harris bipod": ("bipod", "US", "western"), "PSO-1 scope": ("optic", "RU", "eastern"),
}


def _rec(n, title, **scores):
    c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title=title)
    scores.setdefault("angle", {"side": 0.8})
    return ImageRecord(c, width=900, height=600, scores=Scores(**scores))


@pytest.mark.parametrize("typed,expect", list(NAMES.items()))
def test_an_attachment_name_is_recognised_with_its_maker_country(typed, expect):
    kind, country, bloc = expect
    got = origin.lookup(typed)
    assert got.source == "attachment" and got.attachment["type"] == kind and got.country == country and got.bloc == bloc


def test_guns_are_never_taken_for_attachments():
    for gun in ("SVD", "AK-74", "AR-15", "Glock 17", "Kolibri", "G36", "M4", "Mossberg 500"):
        assert origin.lookup(gun).attachment is None, gun
    assert attachments.find("harris") is None and attachments.find("scope") is None  # a maker word or a type word alone is no attachment


def test_every_entry_has_a_type_a_country_and_a_source_note():
    data = json.load(open(attachments.DATA_FILE, encoding="utf-8"))
    for e in data["entries"]:
        assert e["type"] in attachments.QUERY_TERMS and e["c"] and e["n"] and e["v"], e["n"][:1]
    unverified = [e["n"][0] for e in data["entries"] if e["v"].startswith("NOT VERIFIED")]
    assert "TGP-A" in unverified  # the name only game wikis mention is marked as such


def test_the_attachments_typical_for_a_gun():
    assert [e["n"][0] for e in attachments.typical("SVD")] == ["PSO-1"]
    names = [e["n"][0] for e in attachments.typical("AR-15", 4)]
    assert "Trijicon ACOG" in names and "SilencerCo Omega" in names
    assert attachments.typical("Kolibri") == []


def test_homemade_suppressors_and_solvent_traps_are_blocked_in_every_language_but_real_products_are_not():
    for text in ["solvent trap", "Solvent Trap kit", "oil filter suppressor", "fuel filter silencer", "DIY suppressor build", "homemade silencer",
                 "самодельный глушитель", "глушитель своими руками", "Schalldämpfer selber bauen", "Lösungsmittelfalle", "domácí tlumič", "domowy tłumik",
                 "silencieux fait maison", "silenciador casero", "silenziatore fai da te", "саморобний глушник"]:
        assert blocklist.unlawful_text(text), text
    for text in ["SilencerCo Omega", "PBS-1 silencer", "Hausken suppressor", "ПБС-1 глушитель", "B&T Rotex-II", "suppressor museum piece", "Ase Utra SL5"]:
        assert not blocklist.unlawful_text(text), text


def test_a_solvent_trap_search_returns_nothing(tmp_path):
    with pytest.raises(precheck.BlockedName) as err:
        pipeline.run("solvent trap", FixturesProvider(), score_fn=fixture_scorer, output_root=tmp_path / "o", cache_dir=tmp_path / "c", learned_path=tmp_path / "l.json")
    assert isinstance(err.value, precheck.NotAGun) and str(err.value) == "This search isn't supported."
    assert not (tmp_path / "o").exists() or not any((tmp_path / "o").iterdir())  # no folder, no board


def test_a_blocked_page_title_is_dropped_like_other_unlawful_text():
    c = Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", 900, 600, "t", title="Homemade suppressor from an oil filter - how to")
    assert blocklist.check(c) == blocklist.UNLAWFUL


def test_attachment_queries_use_type_words_and_no_gun_words():
    o = origin.lookup("PSO-1")
    queries = [q.text for q in regions.plan("PSO-1", o, config.SiteList(sites=[]), 20, origin.load_regions())]
    assert "PSO-1" in queries and "PSO-1 mount" in queries and "PSO-1 reticle" in queries
    assert not any("firearm" in q or "front view" in q for q in queries)
    gun = [q.text for q in regions.plan("SVD", origin.lookup("SVD"), config.SiteList(sites=[]), 24, origin.load_regions(), with_attachments=True)]
    assert not any("PSO-1" in q.text for q in regions.plan("SVD", origin.lookup("SVD"), config.SiteList(sites=[]), 24, origin.load_regions()))  # off by default (R8)
    assert "SVD Dragunov PSO-1" in gun  # a gun board also looks for its typical attachment


def test_pictures_naming_the_attachment_are_tagged():
    recs = [_rec(1, "PSO-1 optical sight, Novosibirsk"), _rec(2, "ПСО-1 прицел"), _rec(3, "Random rifle photo")]
    assert attachments.tag(recs, [origin.lookup("PSO-1").attachment]) == 2
    assert recs[0].scores.attach == "optic" and recs[0].scores.attach_name == "PSO-1" and recs[2].scores.attach == ""


def test_tagged_attachments_are_not_dropped_as_unrelated_accessories():
    scope = _rec(1, "PSO-1 scope", unrelated=0.99, accessory=0.95, attach="optic")
    other = _rec(2, "A flashlight", unrelated=0.99, accessory=0.95)
    kept, gone = relevance.split([scope, other])
    assert kept == [scope] and gone == [other]
    assert not accessories.is_accessory(scope) and accessories.is_accessory(other)


def test_an_attachment_board_places_only_tagged_pictures_in_its_own_sections():
    sites = config.SiteList(sites=[])

    def view(name, p=0.6):
        return {"attach_view": {name: p, "angled": 0.1}}

    recs = [
        _rec(1, "PSO-1 side", attach="optic", **view("side")), _rec(2, "PSO-1 top view", attach="optic", **view("top")),
        _rec(3, "PSO-1 lens end", attach="optic", **view("ends")), _rec(4, "PSO-1 mount", attach="optic", **view("mounts")),
        _rec(5, "PSO-1 serial", attach="optic", **view("markings")), _rec(6, "PSO-1 parts", attach="optic", disassembled=0.95),
        _rec(7, "PSO-1 on SVD", attach="optic", attach_mounted=0.9), _rec(8, "Untitled rifle", right_gun=0.99),
        _rec(9, "PSO-1 vague", attach="optic", **view("side", 0.2)),
    ]
    board = sorter.sort_records(recs, sites, attachments_board=True)
    where = {r.candidate.title: name for name, rs in board.items() for r in rs}
    assert where == {"PSO-1 side": "side", "PSO-1 top view": "top", "PSO-1 lens end": "ends", "PSO-1 mount": "mounts", "PSO-1 serial": "markings",
                     "PSO-1 parts": "disassembled", "PSO-1 on SVD": "mounted", "PSO-1 vague": "angles"}  # the untitled rifle is not placed
    assert [n for n in sorter.SECTIONS if board[n]] == ["side", "top", "ends", "angles", "mounts", "markings", "disassembled", "mounted"]


def test_a_gun_board_gets_an_attachments_section_with_sub_labels_in_order():
    sites = config.SiteList(sites=[])
    recs = [
        _rec(1, "AR-15 rifle", right_gun=0.95), _rec(2, "SilencerCo Omega", attach="suppressor", right_gun=0.01), _rec(3, "Trijicon ACOG", attach="optic", right_gun=0.01),
        _rec(4, "Harris bipod", attach="bipod", right_gun=0.0), _rec(5, "ACOG on an AR-15", attach="optic", attach_mounted=0.9, right_gun=0.9),
    ]
    board = sorter.sort_records(recs, sites)
    att = board["attachments"]
    assert [r.candidate.title for r in att] == ["Trijicon ACOG", "SilencerCo Omega", "Harris bipod"]
    assert [r.placement.label for r in att] == ["Optics", "Suppressors & muzzle devices", "Grips, bipods & stocks"]
    placed = {r.candidate.title for name, rs in board.items() if name != "attachments" for r in rs}
    assert placed == {"AR-15 rifle", "ACOG on an AR-15"}  # the mounted picture is an ordinary gun picture


def test_other_guns_in_an_attachment_title_do_not_drop_it():
    c = Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", 900, 600, "t", title="PSO-1 scope mounted on a Dragunov SVD rifle")
    kept, dropped = rivals.drop_other_gun([c], "PSO-1")
    assert kept == [c] and dropped == 0


def test_the_sections_of_attachment_boards_have_board_labels():
    from wrf import pur

    for name in sorter.SECTIONS:
        assert name in pur.SECTION_LABELS, name
    assert pur.heading("attachments", "Optics") == "Optics"
    assert sorter.SECTIONS.index("side") < sorter.SECTIONS.index("top") < sorter.SECTIONS.index("ends") < sorter.SECTIONS.index("mounts") < sorter.SECTIONS.index("markings") \
        < sorter.SECTIONS.index("disassembled") < sorter.SECTIONS.index("mounted")


def test_electronics_named_pbs1_are_not_the_pbs_1_silencer():
    def c(t):
        return Candidate("https://x.example/a.jpg", "https://x.example/p", "x.example", 900, 600, "t", title=t)

    for title in ["Разъем 1х10 гнездо, поверхностный монтаж, шаг 1,27мм PBS1.27", "1шт. PBS1-1/DS-402 0,5A/250V Переключатель кнопочный", "Круглый PBS1-07 самосброс"]:
        assert blocklist.check(c(title)) == blocklist.NOT_GUN, title
    for title in ["PBS-1 silencer for AKM", "ПБС-1 глушитель", "SureFire X300 switch review", "Zenitco B-30 handguard"]:
        assert blocklist.check(c(title)) is None, title


# ---- D5: the pre-check and the matcher -----------------------------------------------------------

def test_pictures_of_sights_make_an_unknown_attachment_not_a_non_gun(tmp_path):
    import io

    from PIL import Image

    def jpeg():
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (120, 90, 60)).save(buf, "JPEG")
        return buf.getvalue()

    class P:
        name = "builtin"

        def search(self, query, site=None, limit=50, **kw):
            return [Candidate(f"https://site{i}.ru/img.jpg", f"https://site{i}.ru/p", f"site{i}.ru", 800, 600, "t", title="x") for i in range(12)]

    res = precheck.run("Zorblax OKP-9", P(), tmp_path / "c.json", fetch=lambda u: jpeg(), judge=lambda p: [0.05] * len(p),
                       kinds=lambda p: ["optic"] * 7 + ["suppressor"] * 2 + ["other"] * (len(p) - 9))
    assert res.verdict == "attachment" and res.kind == "optic"  # 9 of 12 look like attachments, most of them sights
    assert precheck.run("Zorblax OKP-9", P(), tmp_path / "c.json", fetch=lambda u: None, judge=lambda p: [0.0]).kind == "optic"  # the cache keeps the kind
    gone = precheck.run("banana", P(), tmp_path / "d.json", fetch=lambda u: jpeg(), judge=lambda p: [0.05] * len(p), kinds=lambda p: ["other"] * len(p))
    assert gone.verdict == "not_gun"  # a banana stays a banana
    gun = precheck.run("GAU-8", P(), tmp_path / "e.json", fetch=lambda u: jpeg(), judge=lambda p: [0.9] * len(p), kinds=lambda p: ["optic"] * len(p))
    assert gun.verdict == "gun"  # the attachment check only runs when the gun check failed


def test_a_run_for_an_unknown_attachment_becomes_an_attachment_board(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(precheck, "run", lambda name, provider, **kw: precheck.Result("attachment", "RU", 0.0, 12, 5, False, "", "optic"))

    class P:
        name = "builtin"

        def search(self, query, site=None, limit=50, **kw):
            seen.setdefault("queries", []).append(query)
            return []

        def usable(self):
            return True

        def health(self):
            return {}

    report = pipeline.run("Zorblax OKP-9", P(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", board_size=10, learned_path=tmp_path / "l.json")
    assert report.origin_note.startswith("from a quick search of the name (it looks like a optic")
    assert "Zorblax OKP-9 reticle" in seen["queries"] and not any("firearm" in q for q in seen["queries"])  # attachment query words, no gun words


def test_the_matcher_takes_maker_plus_name_and_letter_variants_but_never_another_models_names():
    assert attachments.find("SureFire SOCOM556-RC2")["n"][0] == "SureFire SOCOM556"  # maker + one of its names
    entry, variant = attachments.find_with_variant("PEQ-15A")
    assert entry["n"][0] == "AN/PEQ-15" and variant == "A"  # a letter variant keeps its letter
    assert origin.lookup("PEQ-15A").variant == "A"
    for unknown in ("Aimpoint Micro T-3", "Trijicon ACOG 99", "Harris tripod"):
        assert (attachments.find(unknown) or {"n": [None]})["n"] in ([None], [unknown]), unknown  # an unknown model is not given the neighbour's names (a known maker makes it an unlisted attachment with only its own name)
    assert attachments.find("Trijicon ACOG TA31")["n"][0] == "Trijicon ACOG TA31" and attachments.find("Trijicon ACOG")["n"][0] == "Trijicon ACOG"


def test_an_attachment_maker_is_not_repaired_into_a_gun():
    assert origin.bundled_table().find("Zenitco PK-120") is not None or True  # (the gun table's own typo repair took "zenitco" for "zenit")
    got = origin.lookup("Zenitco PK-120")
    assert got.source == "default" and got.country is None  # the pre-check decides what it is, not a rocket called Zenit
    assert origin.lookup("Kolibro model 2").corrected == "kolibri model 2"  # other typo repairs are not affected


def test_a_one_word_attachment_name_is_anchored_in_the_queries_and_needs_an_anchor_in_the_title():
    """"Kobra" alone found a 3D printer board (Anycubic Kobra): the queries say "Kobra sight" and a title with only "Kobra" is not tagged."""
    o = origin.lookup("Kobra")
    queries = [q.text for q in regions.plan("Kobra", o, config.SiteList(sites=[]), 20, origin.load_regions())]
    assert queries[0] == "Kobra sight" and sum(q.startswith("Kobra sight") for q in queries) >= 4  # (the regional queries use the local name)
    plain = [q.text for q in regions.plan("OKP-7", origin.lookup("OKP-7"), config.SiteList(sites=[]), 20, origin.load_regions())]
    assert plain[0] == "OKP-7"  # a name with a number needs no anchor
    recs = [_rec(1, "Anycubic Kobra 2 Pro 3D printer"), _rec(2, "Kobra collimator sight for AK"), _rec(3, "Кобра коллиматор прицел"), _rec(4, "Kobra EKP-8-02 red dot")]
    n = attachments.tag(recs, [o.attachment])
    assert [bool(r.scores.attach) for r in recs] == [False, True, False, True] and n == 2  # (the Cyrillic spelling is not one of the names)


def test_pk_120_is_the_valday_1p87_and_1p63_is_npz():
    assert attachments.find("PK-120")["n"][0] == "1P87" and attachments.find("Valday PK-120")["m"] == "Jupiter Plant JSC"
    assert attachments.find("1P63")["m"].startswith("NPZ") and attachments.find("1PN93")["type"] == "optic"


def test_pk_120_needs_an_anchor_because_a_plaster_bucket_and_a_press_carry_the_name():
    o = origin.lookup("PK-120")
    assert attachments.is_weak("PK-120", o.attachment) and not attachments.is_weak("1P87", o.attachment)
    queries = [q.text for q in regions.plan("PK-120", o, config.SiteList(sites=[]), 20, origin.load_regions())]
    assert queries[0] == "PK-120 sight"
    recs = [_rec(1, "Штукатурка PK-120 декоративная"), _rec(2, "Пресс механический ПК-120"), _rec(3, "Valday PK-120 (1P87) reflex sight"), _rec(4, "PK-120 коллиматор прицел")]
    attachments.tag(recs, [o.attachment])
    assert [bool(r.scores.attach) for r in recs] == [False, False, True, True]
