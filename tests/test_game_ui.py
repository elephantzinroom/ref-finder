"""B8: game inventory / stats screens without a game name are dropped by their text (2+ UI signs)."""

import numpy as np

from wrf import clip_prompts, config, game_ui
from wrf.models import Candidate, ImageRecord, Scores


def _rec(n, ui=0.0, game=0.0, emb=None):
    c = Candidate(f"https://a.example/{n}.jpg", "https://a.example/p", "a.example", 900, 600, "t", title="x")
    r = ImageRecord(c, width=900, height=600, scores=Scores(ui=ui, game=game))
    r.path, r.embedding = f"/pics/{n}.jpg", emb
    return r


def test_the_asha_12_inventory_screen_has_three_signs():
    found = game_ui.signs("Автоматы АШ-12 | +15 30/30/261 6,45 кг")
    assert [f.split(":")[0] for f in found] == ["ammo counter", "upgrade mark", "category header"]


def test_ordinary_captions_and_spec_tables_have_fewer_than_two_signs():
    for text in ["Weight 4.5 kg Caliber 5.56 Barrel 16 in", "ASh-12 12.7x55 assault rifle, 2/3 view 1/4", "Pistols for sale 45 / 2000",
                 "Glock 17 Gen 4 9x19 mm Austria 1982", "Damage to the finish, level 3 shipping", "", "Sturmgewehr 44 Museum 1944"]:
        assert len(game_ui.signs(text)) < game_ui.MIN_SIGNS, text


def test_signs_in_the_region_languages():
    assert len(game_ui.signs("Урон 45 Уровень 3 Улучшение")) >= 2  # ru: three stat words
    assert len(game_ui.signs("Schaden 45 Stufe 3 Verbesserung")) >= 2  # de
    assert len(game_ui.signs("Poškození 45 Úroveň 3 Vylepšení")) >= 2  # cs
    assert len(game_ui.signs("Sturmgewehre 3.5 kg 12 / 30 / 120")) >= 2  # category header beside numbers + an ammo counter
    assert game_ui.signs("Assault rifles AK-74 +3 Damage 52")[0] == "upgrade mark"


def test_split_drops_only_pictures_with_two_signs_and_reads_every_game_screen_like_picture_on_a_small_board():
    texts = {"/pics/1.jpg": "Автоматы АШ-12 | +15 30/30/261 6,45 кг", "/pics/2.jpg": "АШ-12 12,7х55", "/pics/3.jpg": "30/30/261", "/pics/4.jpg": "Damage 45 Level 3 Upgrade 7"}
    read_paths = []

    def read(path):
        read_paths.append(str(path).replace("\\", "/"))
        return texts.get(str(path).replace("\\", "/"), "")

    recs = [_rec(i, ui=0.1 * i) for i in (1, 2, 3, 4)] + [_rec(5)]
    kept, gone = game_ui.split(recs, read=read)
    assert {r.path for r in gone} == {"/pics/1.jpg", "/pics/4.jpg"} and len(kept) == 3
    assert "ammo counter" in gone[0].scores.ui_signs or "ammo counter" in gone[1].scores.ui_signs
    assert len(read_paths) == 4  # fewer than UI_READ_ALL pictures: every picture that looks a little like a game screen is read; the plain photo (ui 0) is not


def test_a_big_board_reads_only_the_most_ui_like_pictures():
    recs = [_rec(i, ui=i / 100) for i in range(config.UI_READ_ALL + 10)]
    read_paths = []
    game_ui.split(recs, read=lambda p: read_paths.append(str(p)) or "")
    assert len(read_paths) == config.UI_READ_ALL
    assert any(p.endswith(f"{config.UI_READ_ALL + 9}.jpg") for p in read_paths) and not any(p.endswith("/0.jpg") or p.endswith("\0.jpg") for p in read_paths)


def test_pictures_without_a_file_are_skipped_and_the_ui_prompts_exist():
    r = _rec(1)
    r.path = None
    kept, gone = game_ui.split([r], read=lambda p: "30/30/261 +15")
    assert kept == [r] and gone == []
    assert len(clip_prompts.UI_PROMPTS) == 3 and "inventory" in clip_prompts.UI_PROMPTS[0]
    game_ui.ui_scores([_rec(2, emb=None)], "ASh-12")  # no embedding: nothing happens


def test_a_picture_that_looks_surely_like_a_game_hud_is_dropped_without_reading():
    hud, photo = _rec(1, ui=0.98), _rec(2, ui=0.2)
    read_paths = []
    kept, gone = game_ui.split([hud, photo], read=lambda p: read_paths.append(str(p)) or "")
    assert gone == [hud] and kept == [photo] and "HUD" in hud.scores.ui_signs
    assert len(read_paths) == 1  # only the other picture was read


def test_pictures_that_look_like_plain_photos_are_not_read_at_all():
    plain, faint, render = _rec(1, ui=0.02), _rec(2, ui=0.1), _rec(3, ui=0.02)
    render.scores.game = 0.5
    read_paths = []
    game_ui.split([plain, faint, render], read=lambda p: read_paths.append(str(p).replace("\\", "/")) or "")
    assert sorted(read_paths) == ["/pics/2.jpg", "/pics/3.jpg"]  # F5: below config.UI_READ_MIN and config.UI_READ_GAME_MIN nothing is read
