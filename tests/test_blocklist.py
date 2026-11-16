import pytest

from wrf import blocklist, config, fakes
from wrf.models import Candidate, ImageRecord, Scores

STOCK_SITES = [
    "shutterstock.com", "istockphoto.com", "gettyimages.com", "alamy.com", "dreamstime.com",
    "123rf.com", "depositphotos.com", "stock.adobe.com", "agefotostock.com", "pond5.com",
    "bigstockphoto.com", "canstockphoto.com", "fotolia.com", "vecteezy.com", "freepik.com",
    "pixta.jp", "colourbox.com", "superstock.com", "masterfile.com", "eyeem.com",
]


def cand(image="https://img.example/a.jpg", page="https://page.example/a", domain="page.example", title=""):
    return Candidate(image, page, domain, None, None, "t", title=title)


# ---- A: stock sites --------------------------------------------------------------------

@pytest.mark.parametrize("site", STOCK_SITES)
def test_every_listed_stock_site_is_blocked_by_page_or_image_domain(site):
    assert blocklist.check(cand(page=f"https://{site}/photo/123", domain=site)) == blocklist.STOCK
    assert blocklist.check(cand(image=f"https://cdn.{site}/p.jpg")) == blocklist.STOCK
    assert blocklist.check(cand(domain=f"www.{site}")) == blocklist.STOCK  # www / subdomains


def test_stock_image_hosted_on_a_stock_cdn_under_a_non_stock_page():
    """A real case: a Wikipedia file page whose image is served from Alamy."""
    c = cand(image="https://c8.alamy.com/comp/KKGDJG/ak-74.jpg",
             page="https://en.wikipedia.org/wiki/File:AK-74.jpg", domain="en.wikipedia.org")
    assert blocklist.check(c) == blocklist.STOCK


def test_lookalike_domains_and_other_mainstream_sites_are_not_blocked():
    for domain in ("notshutterstock.com", "shutterstock.com.evil.test", "mygetty.example",
                   "pinterest.com", "wikimedia.org", "flickr.com", "adobe.com", "smugmug.com"):
        assert blocklist.check(cand(page=f"https://{domain}/x", domain=domain,
                                    image=f"https://{domain}/i.jpg")) is None, domain


def test_adobe_stock_blocked_but_plain_adobe_is_not():
    assert blocklist.check(cand(page="https://stock.adobe.com/images/ar15/1", domain="stock.adobe.com"))
    assert blocklist.check(cand(page="https://www.adobe.com/products/photoshop", domain="adobe.com")) is None


@pytest.mark.parametrize("url", [
    "https://x.test/images/ar15-watermark.jpg",
    "https://x.test/WATERMARKED/ar15.jpg",
    "https://x.test/img/preview/ar15.jpg",
    "https://x.test/img/ar15_preview.jpg",
    "https://x.test/img/ar15-wm.jpg",
    "https://x.test/stock-photo-ar15-rifle.jpg",
    "https://x.test/stockphotos/ar15.jpg",
])
def test_watermark_and_preview_markers_in_image_urls(url):
    assert blocklist.check(cand(image=url)) == blocklist.WATERMARK


@pytest.mark.parametrize("url", [
    "https://x.test/images/ar15-side.jpg",
    "https://x.test/images/ar15-previewing-notes.jpg",  # not the whole word "preview"
    "https://x.test/images/swim-wear.jpg",  # "wm" only as a whole token counts
    "https://x.test/images/stockpile.jpg",
])
def test_harmless_urls_are_not_marked(url):
    assert blocklist.check(cand(image=url)) is None


# ---- B: airsoft / replica / toy / prop, text layer ---------------------------------------

@pytest.mark.parametrize("title", [
    "M4A1 Airsoft AEG", "Glock 17 REPLICA", "Softair Glock 17", "Gel blaster AR-15",
    "gel-blaster rifle", "BB gun AR-15", "bb-gun pistol", "Toy gun for kids", "Prop gun M16",
    "Cosplay AK-74", "3D printed Glock 17", "3d-printed lower", "Nerf Elite rifle",
    "Rubber gun pistol",
    "Страйкбол AK-74", "Страйкбольный пистолет WE Glock", "Реплика АК-74", "Муляж автомата",
    "Airsoftová zbraň Glock", "Replika AK-74", "Atrapa pistole", "Softair Pistole Glock 17",
    "Replika pistoletu", "Atrapa karabinu",
])
def test_text_terms_in_title_across_languages(title):
    assert blocklist.check(cand(title=title)) == blocklist.AIRSOFT_TEXT


def test_terms_match_in_image_page_urls_and_domain_with_separators():
    assert blocklist.check(cand(image="https://x.test/gallery/replica_ak74.jpg")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(page="https://x.test/shop/bb-gun/glock-17")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(image="https://x.test/%D1%80%D0%B5%D0%BF%D0%BB%D0%B8%D0%BA%D0%B0.jpg")) \
        == blocklist.AIRSOFT_TEXT  # percent-encoded "реплика"
    assert blocklist.check(cand(domain="replica-guns.example", page="https://replica-guns.example/a")) \
        == blocklist.AIRSOFT_TEXT


def test_whole_words_only_so_real_guns_are_left_alone():
    for title in ("Glock 17 Gen 4 field strip", "Replicate the build", "Dummy-proof cleaning guide",
                  "Colt AR-15 SP1 original", "Smith & Wesson M&P15", "Autocannon", "Airsoftware"):
        assert blocklist.check(cand(title=title)) is None, title


def test_airsoft_shop_domains_and_stems():
    for domain in ("evike.com", "www.airsoftgi.com", "shop.redwolfairsoft.com", "airgundepot.com",
                   "airsoftmegastore.com", "gunfire.com"):
        assert blocklist.check(cand(page=f"https://{domain}/p", domain=domain)) == blocklist.AIRSOFT_DOMAIN
    # compound shop names are caught by the stem rule
    assert blocklist.check(cand(page="https://airsoftpalace.example/a", domain="airsoftpalace.example")) \
        == blocklist.AIRSOFT_DOMAIN
    assert blocklist.check(cand(page="https://best-softair-shop.example/a", domain="softairshop.example")) \
        == blocklist.AIRSOFT_DOMAIN


def test_first_rule_wins_and_filter_counts():
    cands = [
        cand(title="Colt AR-15"),
        cand(page="https://shutterstock.com/x", domain="shutterstock.com", title="Airsoft"),  # stock first
        cand(title="Airsoft M4"),
        cand(image="https://x.test/a-watermark.jpg"),
        cand(title="Glock 17"),
    ]
    kept, counts = blocklist.filter_candidates(cands)
    assert [c.title for c in kept] == ["Colt AR-15", "Glock 17"]
    assert counts == {"stock": 1, "airsoft_text": 1, "watermark": 1}
    assert blocklist.filter_candidates([]) == ([], {})


def test_lists_live_in_regions_toml_and_nothing_user_facing():
    import tomllib

    with open(blocklist.DATA_FILE, "rb") as fh:
        data = blocklist.merge_banned_sections(tomllib.load(fh))
    assert set(STOCK_SITES) <= set(data["blocked"]["stock_domains"])
    assert {"en", "ru", "cs", "de", "pl"} <= set(data["blocked"]["terms"])
    sites_text = open(config.SITES_FILE, encoding="utf-8").read()
    assert "[blocked" not in sites_text  # the hard lists are internal, not user-editable
    sites = config.load_sites()
    assert not set(STOCK_SITES) & set(sites.mainstream)  # stock sites are blocked, not "ranked low"
    assert {"pinterest.*", "wikimedia.org", "imgur.com"} <= set(sites.mainstream)  # others stay ranked low


# ---- B: image layer ---------------------------------------------------------------------

def test_fake_image_layer_threshold_and_split():
    def r(fake):
        return ImageRecord(candidate=cand(), scores=Scores(fake=fake))

    recs = [r(0.1), r(config.FAKE_MAX), r(config.FAKE_MAX - 0.001), r(0.99)]
    real, fake = fakes.split_fakes(recs)
    # 0.20.6: how a picture LOOKS never drops it on its own below FAKE_SURE; over the limit it is kept, marked and ranked lower
    assert [x.scores.fake for x in real] == [0.1, config.FAKE_MAX, config.FAKE_MAX - 0.001]
    assert [x.scores.fake for x in fake] == [0.99]
    assert real[1].scores.look_soft == config.FAKE_MAX and real[0].scores.look_soft == 0.0
    assert fakes.split_fakes([]) == ([], [])


# ---- deactivated / training / cutaway guns are REAL guns ----------------------------------

@pytest.mark.parametrize("title", [
    "Dummy AK-74", "Non-firing AR-15 display", "non firing M16", "Dummy rounds for AR-15",
    "Nefunkční pistole",  # translations of the removed words are free too ("Нестреляющий макет": a mock-up, blocked since R7 unless it says ММГ / деактивированный)
])
def test_dummy_and_non_firing_are_no_longer_blocked(title):
    assert blocklist.check(cand(title=title)) is None


@pytest.mark.parametrize("title", [
    "Deactivated AK-74",
    "DEACTIVATED AK-74 replica",  # allow word beats the replica word
    "Deact Glock 17 airsoft style",
    "Training weapon M4 replica",
    "Cutaway Glock 17 replica",
    "Охолощенное оружие АК-74",
    "Охолощённый АК-74 реплика",
    "Учебное оружие АК-74 муляж",
    "ММГ АК-74 страйкбольный",
    "СХП АК-74 реплика",
    "Макет массо-габаритный АК-74",
    "Deaktivovaná zbraň CZ 75 replika",
    "Deaktivované zbraně airsoftová",
    "Dekowaffe Glock 17",
    "Dekowaffen Replika Softair",
    "Deaktiviert Glock 17 Replik",
    "Broń pozbawiona cech użytkowych replika",
])
def test_allow_list_overrides_the_text_terms(title):
    assert blocklist.check(cand(title=title)) is None


def test_allow_words_in_urls_count_too():
    c = cand(image="https://shop.test/p/deactivated-ak74-replica.jpg")
    assert blocklist.check(c) is None
    c = cand(page="https://shop.test/ohologchennoe/%D0%BE%D1%85%D0%BE%D0%BB%D0%BE%D1%89%D0%B5%D0%BD%D0%BD%D0%BE%D0%B5-replika")
    assert blocklist.check(c) is None  # percent-encoded "охолощенное"


def test_allow_list_never_overrides_stock_watermark_or_airsoft_shops():
    stock = cand(page="https://www.shutterstock.com/x", domain="shutterstock.com", title="Deactivated AK-74")
    assert blocklist.check(stock) == blocklist.STOCK
    wm = cand(image="https://x.test/deactivated-ak74-watermark.jpg", title="Deactivated AK-74")
    assert blocklist.check(wm) == blocklist.WATERMARK
    shop = cand(page="https://evike.com/p/1", domain="evike.com", title="Deactivated AK-74")
    assert blocklist.check(shop) == blocklist.AIRSOFT_DOMAIN
    stem = cand(page="https://airsoftdeals.example/p", domain="airsoftdeals.example", title="Training weapon")
    assert blocklist.check(stem) == blocklist.AIRSOFT_DOMAIN


def test_allow_words_are_whole_words_and_the_real_fakes_stay_blocked():
    # not whole words: no override
    assert blocklist.check(cand(title="Undeactivated airsoft rifle")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="Airsoft M4 dummyммгx")) == blocklist.AIRSOFT_TEXT
    # still blocked without any allow word
    for title in ("Airsoft AK-74", "Replica AK-74", "Страйкбольный АК-74", "Softair Glock"):
        assert blocklist.check(cand(title=title)) == blocklist.AIRSOFT_TEXT


def test_allow_and_removed_words_in_regions_toml():
    import tomllib

    with open(blocklist.DATA_FILE, "rb") as fh:
        blocked = blocklist.merge_banned_sections(tomllib.load(fh))["blocked"]
    terms = {w.casefold() for words in blocked["terms"].values() for w in words}
    assert not terms & {"dummy", "non-firing", "non firing", "dekowaffe", "dekowaffen"}
    allow = {w.casefold() for words in blocked["allow"].values() for w in words}
    required = {"deactivated", "deact", "training weapon", "cutaway", "охолощенное", "учебное", "ммг",
                "схп", "макет массо-габаритный", "deaktivovaná", "deaktivované zbraně", "dekowaffe",
                "dekowaffen", "deaktiviert", "broń pozbawiona cech użytkowych"}
    assert required <= allow


# ---- T26: video games, 3D renders -------------------------------------------------------

GAME_DOMAINS = ["artstation.com", "sketchfab.com", "nexusmods.com", "fandom.com", "wiki.gg", "grabcad.com"]


@pytest.mark.parametrize("site", GAME_DOMAINS)
def test_game_and_3d_model_sites_are_blocked_with_subdomains(site):
    assert blocklist.check(cand(page=f"https://www.{site}/x", domain=f"www.{site}")) == blocklist.GAME_DOMAIN
    assert blocklist.check(cand(page="https://stalker.fandom.com/wiki/PM")) == blocklist.GAME_DOMAIN


@pytest.mark.parametrize("title", [
    "PM Makarov 3D model", "Makarov render", "Makarov | Escape from Tarkov Wiki", "PM skin for Arma 3",
    "Makarov Call of Duty", "Makarov pistol mod for Fallout 4", "Makarov screenshot", "Макаров рендер",
    "Макаров Escape from Tarkov", "Makarov pistol - Atomic Heart",
])
def test_game_words_and_titles_in_the_title_are_blocked(title):
    assert blocklist.check(cand(title=title)) == blocklist.GAME_TEXT


@pytest.mark.parametrize("title", [
    "Zastava M70 Mod. 91 rifle", "Tokarev Mod 38 pistol", "Sauer Mod.38H", "Makarov PM museum photo",
    "Beretta Model 92 field stripped", "Unity Arms rifle", "Metro Arms 1911",
])
def test_real_gun_names_that_look_like_game_words_are_kept(title):
    assert blocklist.check(cand(title=title)) is None


def test_imfdb_is_kept_unless_it_talks_about_games():
    page = "https://www.imfdb.org/wiki/Makarov_PM"
    assert blocklist.check(cand(page=page, domain="www.imfdb.org", title="Makarov PM")) is None
    assert blocklist.check(cand(page=page, domain="www.imfdb.org", title="Makarov PM - Video Games")) == blocklist.GAME_TEXT
    assert blocklist.check(cand(page=page, domain="www.imfdb.org", title="PM in Escape from Tarkov")) == blocklist.GAME_TEXT


def test_game_text_reason_for_free_text_and_airsoft_still_wins_first():
    assert blocklist.game_text_reason("Best Fortnite loadouts") == blocklist.GAME_TEXT
    assert blocklist.game_text_reason("Makarov PM history") is None
    assert blocklist.check(cand(title="airsoft Makarov render")) == blocklist.AIRSOFT_TEXT


# ---- T31: more languages -------------------------------------------------------------------

LANG_CASES = [  # (language, a toy / airsoft title, a deactivated / training title)
    ("zh", "格洛克17 气枪 水弹", "格洛克17 教练枪"),
    ("zh", "仿真枪 玩具枪 评测", "退役枪支 格洛克"),
    ("ja", "グロック17 エアガン レビュー", "グロック17 不活性 訓練用"),
    ("ja", "モデルガン グロック", "訓練銃 グロック"),
    ("ko", "글록17 에어소프트 비비탄", "글록17 비활성 훈련용"),
    ("uk", "Форт 12 страйкбольний пістолет", "Форт 12 знешкоджений"),
    ("hr", "Zastava M70 airsoft replika", "Zastava M70 deaktivirana"),
    ("hr", "Застава М70 реплика", "Застава М70 деактивиран"),
    ("bg", "Арсенал АК еърсофт играчка", "Арсенал АК деактивиран"),
    ("hu", "FEG PA-63 játékpisztoly", "FEG PA-63 hatástalanított"),
    ("ro", "pistol de jucărie PM", "PM dezactivat"),
    ("fi", "Sako TRG lelupistooli", "Sako TRG deaktivoitu"),
    ("sv", "Husqvarna leksakspistol", "Husqvarna deaktiverad"),
    ("it", "Beretta 92 pistola giocattolo softair", "Beretta 92 disattivata"),
    ("fr", "MAS 36 réplique pistolet jouet", "MAS 36 neutralisée"),
    ("es", "Star BM pistola de juguete", "Star BM inutilizada"),
    ("pt", "Taurus PT92 pistola de brinquedo", "Taurus PT92 desativada"),
    ("tr", "MKE Kırıkkale oyuncak tabanca", "MKE Kırıkkale etkisiz hale getirilmiş"),
    ("he", "גלילון רפליקה", "גלילון מנוטרל"),
]


@pytest.mark.parametrize("lang, toy, real", LANG_CASES)
def test_toy_words_in_every_new_language_are_blocked_and_deactivated_words_clear_them(lang, toy, real):
    assert blocklist.check(cand(title=toy)) == blocklist.AIRSOFT_TEXT, lang
    assert blocklist.check(cand(title=toy + " " + real.split()[-1])) in (None, blocklist.AIRSOFT_TEXT)
    assert blocklist.check(cand(title=real)) is None, lang


def test_deactivated_word_overrides_a_toy_word_in_the_same_title_for_cjk():
    assert blocklist.check(cand(title="气枪 教练枪")) is None
    assert blocklist.check(cand(title="エアガン 不活性")) is None


def test_cjk_terms_match_inside_text_without_spaces():
    assert blocklist.check(cand(title="日本最大的气枪专卖店")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="サバゲーフィールド")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="비비탄총을 파는 곳")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="格洛克17手枪 实物照片")) is None  # real-gun title stays


def test_cjk_game_and_render_words():
    assert blocklist.check(cand(title="格洛克17 游戏截图")) == blocklist.GAME_TEXT
    assert blocklist.check(cand(title="グロック17 3Dモデル")) == blocklist.GAME_TEXT
    assert blocklist.check(cand(title="글록17 게임 스크린")) == blocklist.GAME_TEXT


def test_latin_terms_still_need_whole_words_after_the_cjk_change():
    assert blocklist.check(cand(title="Cosplayer Glock")) is None
    assert blocklist.check(cand(title="Glock 17 cosplay")) == blocklist.AIRSOFT_TEXT


# ---- section 14: photographer credits and shop logos are not stock watermarks ---------------------

@pytest.mark.parametrize("title, image", [
    ("AK-74M with a 40 mm grenade launcher. Photo (c) Vitaly V. Kuzmin", "https://upload.wikimedia.org/a/ak-74m_vitaly-kuzmin.jpg"),
    ("Glock 17 - photo by John Smith", "https://shop.example/photo-by-john-smith/glock17_credit.jpg"),
    ("CBM Cold Bore Miracle Mosin Nagant", "https://cbm.example/gallery/cold-bore-miracle-logo-corner.jpg"),
    ("M1 Garand copyright 2019 museum", "https://museum.example/copyright/garand.jpg"),
])
def test_corner_credits_and_brand_logos_are_not_blocked(title, image):
    assert blocklist.check(cand(image=image, title=title, page="https://example.org/gun", domain="example.org")) is None


@pytest.mark.parametrize("image", [
    "https://img.example/gun-watermark-large.jpg", "https://img.example/preview/gun.jpg",
    "https://img.example/stock-photo-gun.jpg", "https://cdn.example/wm/gun.jpg",
])
def test_stock_style_watermarked_previews_are_still_blocked(image):
    assert blocklist.check(cand(image=image)) == blocklist.WATERMARK


# ---- section 17: safety rule (no unlawful trade, no homemade guns) ---------------------------------

@pytest.mark.parametrize("title", [
    'אמל"ח ישראלי - קבוצת טלגרם', "אמל״ח ישראל למכירה", "Homemade gun build guide", "Ghost gun parts kit",
    "Improvised firearm from pipe", "самопал своими руками", "Самодельное оружие фото", "Waffen ohne Waffenschein kaufen",
    "Illegal weapons for sale", "оружие без документов купить", "zip gun",
])
def test_unlawful_trade_and_homemade_guns_are_blocked_whatever_else_matches(title):
    assert blocklist.check(cand(title=title)) == blocklist.UNLAWFUL


def test_the_safety_rule_has_no_allow_list_override():
    assert blocklist.check(cand(title="deactivated homemade gun")) == blocklist.UNLAWFUL


@pytest.mark.parametrize("title", ["Glock 17 Gen 4", "Museum collection: Israeli Galil rifle", "אקדח יריחו 941", "AK-74 deactivated",
                                   "Ghostbusters prop", "Homemade bread"])
def test_ordinary_titles_stay_clear(title):
    assert blocklist.check(cand(title=title)) is None


def test_unlawful_text_for_page_heads_and_the_guard_blocks_such_domains():
    from wrf import guard

    assert blocklist.unlawful_text("Telegram: אמל\"ח ישראלי")
    assert not blocklist.unlawful_text("Weapons museum")
    assert "unlawful" in guard.page_trips("<title>Illegal weapons for sale</title>")
    assert guard.images_trip([("https://x/a.jpg", "https://t.me/s/x", "homemade gun photos")]) == "image unlawful"


def test_mod_means_ministry_of_defence_in_host_names_but_still_game_mod_in_titles():
    assert blocklist.check(cand(page="https://www.mod.gov.rs/eng/arhiva/69", domain="www.mod.gov.rs",
                                image="https://www.mod.gov.rs/multimedia/slike/a.jpg")) is None
    assert blocklist.check(cand(page="https://www.gov.uk/mod.html", domain="mod.uk")) is None
    assert blocklist.check(cand(title="Makarov pistol mod for Skyrim")) == blocklist.GAME_TEXT
    assert blocklist.check(cand(title="Zastava M70 Mod. 91 rifle")) is None


# ---- air guns (2026-10-19) ------------------------------------------------------------------

AIR_TITLES = [
    "Gletcher PM CO2 pistol 4.5 mm", "Crosman air rifle .177 pellet", "Walther PPK/S air pistol", "Umarex Beretta 92 CO2 blowback",
    "Daisy BB gun Red Ryder", "Smith Wesson M&P pellet pistol", "Colt 1911 gas blowback GBB", "KWC Makarov co2 blowback pistol",
    "Пневматический пистолет Макарова МР-654К", "Пневматика Gamo", "Luftpistole Walther PPK", "Luftgewehr Diana 34", "vzduchovka Slavia 630",
    "wiatrówka Gamo", "pistolet pneumatyczny Glock 17", "Glock 17 .177 BB CO2", "Pistolet à air comprimé Glock", "pistola ad aria compressa Beretta 92",
    "气枪 格洛克", "エアガン グロック17", "에어건 글록", "luftpistol Glock 17", "pistola de aire comprimido Glock",
]


@pytest.mark.parametrize("title", AIR_TITLES)
def test_air_guns_are_blocked_in_every_language(title):
    assert blocklist.check(cand(title=title)) == blocklist.AIRSOFT_TEXT, title


REAL_TITLES = [
    "PM Makarov pistol", "Makarov PM blowback slide cycling", "Makarov blowback operated pistol (simple blowback action)",
    "Walther PPK", "Walther PPK/S by Umarex under licence", "Umarex", "Gamo", "Crosman", "Gletcher",
    "Walther P38 receiver", "00 buck pellets in a SPAS-12 shell", "Franchi SPAS-12 shotgun",
    "Deactivated Walther PPK Umarex CO2", "Glock 17 Gen 4", "Mosin Nagant 91/30",
]


@pytest.mark.parametrize("title", REAL_TITLES)
def test_real_guns_are_kept_blowback_alone_and_a_maker_alone_do_not_block(title):
    assert blocklist.check(cand(title=title)) is None, title


def test_a_maker_blocks_only_together_with_an_air_gun_word():
    assert blocklist.check(cand(title="Umarex Walther PPK")) is None
    assert blocklist.check(cand(title="Umarex Walther PPK/S CO2")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="Gletcher PM blowback")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="Gamo pellets")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="Makarov blowback")) is None
    assert blocklist.check(cand(title="Deactivated Gletcher PM CO2 blowback")) is None  # the allow-list (deactivated / training / cutaway) still wins
    # (2026-11-16, the live Welrod and Groza runs) a toy cap gun video; a handmade-craft marketplace sells made-to-order models
    assert blocklist.check(cand(title="The Welrod Pistol Shell Ejecting Cap Gun BB 6mm - YouTube")) == blocklist.AIRSOFT_TEXT
    assert blocklist.check(cand(title="Welrod Mk IIA percussion cap and ball comparison")) is None
    assert blocklist.check(cand(title="MAGPUL PTS FPG by KWA review")) == blocklist.AIRSOFT_TEXT
    # Reddit's picture host is named "preview": not a stock preview
    assert blocklist.check(cand(image="https://preview.redd.it/zev-fdp-v0-abc.jpeg?width=640&auto=webp", page="https://www.reddit.com/r/GunPorn/comments/1/zev_fdp/")) is None
    assert blocklist.check(cand(image="https://preview.free3d.com/img/2016/08/a.jpg")) == blocklist.WATERMARK
    assert blocklist.check(cand(title="OTs-14 Groza", domain="livemaster.ru", page="https://www.livemaster.ru/item/1-groza")) is not None


def test_the_clip_replica_prompt_is_not_in_the_fake_question():
    from wrf import classify

    # removed 2026-10-22: it scored real Makarovs / Walther PPKs 0.85-0.99 (CO2 copies look identical); the text rules carry the air-gun block
    assert "a CO2 air pistol replica" not in classify.FAKE_PROMPTS and "an airsoft gun" in classify.FAKE_PROMPTS
