"""(2026-11-14) Two boards the user found bad before release: the Swedish Ak 5 (typed "Bofors AK5": few pictures, Bofors cannons) and the Malyuk
(volcanoes, stoves, the SBU chief, baby formula). Fixed in the gun table, the collision list and a region of its own for Sweden."""

from __future__ import annotations

from wrf import ambiguity, origin, plan_view, rivals



def test_the_ak5_is_named_by_its_swedish_names_and_searched_as_ak_5():
    for typed in ("Bofors AK5", "Ak 5"):
        where = origin.lookup(typed)
        assert where.manufacturer == "Bofors Carl Gustaf" and where.country == "SE"
        keys = rivals.naming_keys(typed)
        assert rivals.names_ours("File:Ak 5D Prototype 001.jpg", keys) and rivals.names_ours("Automatkarbin 5 Bertil (ak 5b)", keys)
    plan = plan_view.text("Bofors AK5", 60, False)
    assert "search name: 'Ak 5'" in plan and "Ak 5 gevär" in plan and "Bofors AK5 " not in plan
    assert " fi " not in plan and "detaljbilder" in plan  # Swedish words, not Finnish ones


def test_the_fn_fnc_no_longer_owns_the_ak5_names():
    assert "Ak 5" not in origin.lookup("FN FNC").names


def test_bofors_artillery_titles_are_dropped_for_the_ak5():
    entry = ambiguity.collision_for("Bofors AK5")
    assert entry and not entry.get("strict")
    for title in ("40mm Bofors anti-aircraft guns aboard the USS Yorktown", "Bofors SAK 40/L70 Mk.3 naval gun", "20-мм автоматические пушки Бофорс"):
        assert ambiguity.collision_hit(title, entry), title
    assert not ambiguity.collision_hit("Ak 5C with Aimpoint, Swedish Army", entry)
    # (0.29.4) "AK 5.45" / "AK 5.56" are Kalashnikov calibres, not the Ak 5: the user's run let AK magazines and Vepr rifles in through them
    for title in ("Магазин для АК 5.45 на 30 патронов", "Khyber Pass Steel Ribbed AK 5.56 30rd Magazine", "Vepr FM AK-74 5.45x39mm", "PSA AK-V 9mm Review"):
        assert ambiguity.collision_hit(title, entry), title
    for title in ("Ak5. Автоматический карабин. (Швеция)", "File:Ak 5 early production example, AM.009994, 01.jpg", "Automatkarbin 5 - Wikipedia"):
        assert not ambiguity.collision_hit(title, entry), title


def test_the_malyuk_has_no_volcano_names_and_its_other_meanings_are_dropped():
    where = origin.lookup("Malyuk")
    assert not any("вулкан" in n.casefold() or "vulkan" in n.casefold() or "vulcan" in n.casefold() for n in where.names)
    assert where.labels.get("uk") == "Малюк" and where.labels.get("ru") == "Малюк"
    keys = rivals.naming_keys("Malyuk")
    assert not rivals.names_ours("Вулкан Ключевская сопка", keys) and rivals.names_ours("IPI Malyuk bullpup", keys)
    entry = ambiguity.collision_for("Malyuk")
    assert entry and entry.get("strict")
    for title in ("Глава СБУ Малюк заочно арестован", "Ukraine's spy chief Vasyl Maliuk resigns", "Malyuk Premium-1 сухая детская молочная смесь"):
        assert ambiguity.collision_hit(title, entry), title
    assert not ambiguity.collision_hit("How Ukraine's indigenous rifle Malyuk is helping its special forces", entry)
    # (0.29.5) the SBU chief in news titles: his name declined, his dismissal, his air-defence claims
    for title in ("Увольнение Малюка на грани срыва", "Знищено 48% систем ППО Панцир, - Малюк"):
        assert ambiguity.collision_hit(title, entry), title
    for title in ('Фото Военнослужащий демонстрирует автомат "Малюк"', 'Тест украинского автомата МАЛЮК'):
        assert not ambiguity.collision_hit(title, entry), title
    assert "Вулкан" not in plan_view.text("Malyuk", 60, False)


def test_malyuk_titles_with_vulkan_or_bullpup_are_kept_and_uzbek_formula_dropped():
    # (2026-11-15) the user's second Malyuk run: 60 titles like 'Автомат Малюк (Вулкан)' and 109 like 'Malyuk bullpup' were dropped
    entry = ambiguity.collision_for("Malyuk")
    where = origin.lookup("Malyuk")
    local = {v for v in where.labels.values() if v and origin.has_cyrillic(v)}
    for title in ("Автомат Малюк (Вулкан) - YouTube", "Vulcan / Malyuk: Ukraine's Bullpup - The Armourers Bench", "Malyuk bullpup out of the Ukraine"):
        assert not ambiguity.collision_hit(title, entry), title
        assert ambiguity.title_ok(title, set(), local), title
    for title in ("Bolalar quruq sutli aralashmasi Malyuk Standart 4", 'Südlü qarışıq "Malyuk-1" 0-6 aylıq 350 q'):
        assert ambiguity.collision_hit(title, entry), title
    # people who share the name are still dropped: no weapon word in the title
    assert not ambiguity.title_ok("Malyuk, Mariya P. - Samara University", set(), local)


def test_a_strict_ambiguous_name_always_needs_the_name_on_the_board():
    from types import SimpleNamespace

    def rec(title):
        return SimpleNamespace(candidate=SimpleNamespace(title=title, page_url="https://example.org/a", image_url="https://example.org/a.jpg", domain="example.org"))

    records = [rec(f"IPI Malyuk bullpup photo {i}") for i in range(40)] + [rec("Blunt Hand Weapons - Medieval Armoury")]
    named = rivals.evidence_filter(records, "Malyuk", SimpleNamespace(ambiguous_strict=True, named_pictures=0))
    assert named is not None and not named(records[-1]) and named(records[0])
    assert rivals.evidence_filter(records, "Malyuk", SimpleNamespace(ambiguous_strict=False, named_pictures=0)) is None


def test_a_removed_name_stays_removed_even_when_a_synonym_has_it():
    assert "Вулкан (автомат)" not in origin.lookup("Malyuk").names
