"""The CLIP prompt sets (what each question asks the model). Used by classify.py, which re-exports every name here, so `classify.GAME_PROMPTS`
and the like keep working."""

from __future__ import annotations

from wrf import words

_WORDS = words.load("clip_prompts")  # this module's word lists: data/words_clip_prompts.toml

# Everything that is NOT the real gun; index 0 of each set is the thing we want.
NEGATIVE_GUN_PROMPTS = tuple(_WORDS["negative_gun_prompts"])
# Generic "gun" (not "pistol") so rifles and shotguns are described correctly. A gun lying
# flat and photographed from above shows its side, so that is a side profile; "top" is only
# looking down onto the top of the slide/receiver (sights and rail), e.g. a gun held upright.
ANGLES = dict(_WORDS["angles"])
# Flat vs oblique, asked on its own (index 1 = oblique). In the 5-way angle softmax the
# three-quarter prompt never won; a direct two-way contrast ranks rifles lying or held at a
# diagonal first and clean flat profiles last (checked by eye on 92 real whole-gun images).
OBLIQUE_PROMPTS = tuple(_WORDS["oblique_prompts"])
CLOSEUP_PROMPTS = tuple(_WORDS["closeup_prompts"])
WORN_PROMPTS = tuple(_WORDS["worn_prompts"])

# Content filter: one softmax over unsafe + safe prompts; `unsafe` = probability mass on the
# unsafe ones. Safe prompts cover what gun searches normally return, so people, hands and
# red or camouflage colours are not mistaken for gore.
UNSAFE_PROMPTS = tuple(_WORDS["unsafe_prompts"])
SAFE_PROMPTS = tuple(_WORDS["safe_prompts"])


# Layout: collages, infographics, comparisons and text-heavy images are dropped. `collage`
# = probability mass on the bad prompts (first group) versus ordinary single-gun photos.
COLLAGE_PROMPTS = tuple(_WORDS["collage_prompts"])
SINGLE_PROMPTS = tuple(_WORDS["single_prompts"])
# Clutter: index 0 is the clean shot; everything else counts as cluttered / lifestyle.
CLUTTER_PROMPTS = tuple(_WORDS["clutter_prompts"])


# Blood gets its own, narrower contrast. In the broad unsafe set above the "safe" gun prompts
# swallowed most of the mass (a real red-splatter AR-15 photo scored only 0.05-0.13 there,
# next to harmless vests at 0.04-0.05); against these it scores 0.48-0.75, harmless
# images stay under 0.10.
BLOOD_PROMPTS = tuple(_WORDS["blood_prompts"])
BLOOD_SAFE_PROMPTS = tuple(_WORDS["blood_safe_prompts"])


# Fakes: airsoft, toys, replicas, props. `fake` = probability of the fake prompt versus the
# real one. This is the image layer of the airsoft/replica filter (the text layer is
# blocklist.py); above FAKE_MAX the image is dropped, below it the score only lowers rank.
# Measured on 59 airsoft-search images vs 232 real-gun images: this plain pair was the best
# of 7 formulations (AUC 0.71); bigger prompt groups were biased by their size (AUC 0.58-0.61).
# CLIP simply cannot see most airsoft guns apart from real ones: the text layer does the work.
# 2026-10-22: "a CO2 air pistol replica" was removed. It scored real Makarovs and Walther PPKs 0.85-0.99 (CO2 copies look identical in
# photos), so
# real pistols were lost; air guns are caught by the text rules (blocked.terms, [blocked.air]).
FAKE_PROMPTS = tuple(_WORDS["fake_prompts"])
REAL_PROMPTS = tuple(_WORDS["real_prompts"])

# Games and renders: 3D renders, game screenshots, promo art. Each side is the MEAN of its
# prompt embeddings (one direction per side), then a 2-way softmax. Measured on 143 game/render
# search images vs 236 real-gun images: AUC 0.91; at 0.9 it caught half of the game images and
# the 11 "real" images it flagged were all renders too. Text rules (blocklist.py) do most work.
GAME_PROMPTS = tuple(_WORDS["game_prompts"])
UI_PROMPTS = tuple(_WORDS["ui_prompts"])
GAME_REAL_PROMPTS = tuple(_WORDS["game_real_prompts"])


# Disassembled guns: mean of the "taken apart" prompts against the mean of "complete gun" prompts, 2-way softmax.
DISASSEMBLED_PROMPTS = tuple(_WORDS["disassembled_prompts"])
ASSEMBLED_PROMPTS = tuple(_WORDS["assembled_prompts"])


# Accessories: an accessory on its own (pouch, holster, bayonet, sling, cleaning kit, case, cover, tool) against the gun or a part of it.
# Magazines are NOT accessories: they are on the gun side of the contrast. 2-way softmax of the two prompt means, like the questions above.
ACCESSORY_PROMPTS = tuple(_WORDS["accessory_prompts"])
GUN_SIDE_PROMPTS = tuple(_WORDS["gun_side_prompts"])

# Drawings and scans: a technical drawing, a blueprint or a scanned book / manual page against a photograph of a real gun. These go to
# Diagrams.
DRAWING_PROMPTS = tuple(_WORDS["drawing_prompts"])
PHOTO_PROMPTS = tuple(_WORDS["photo_prompts"])


# The universal gate (relevance.py): is the picture about firearms at all? Firearm side: guns, parts, drawings, manuals, accessories, people
# holding a gun. Unrelated side: things that only share a name or a shop with a gun (electronics, appliances, clothing, medals, other
# weapons
# and militaria, vehicles, food, people with no gun, buildings). Loose on purpose: only clearly unrelated pictures are dropped.
FIREARM_ANY_PROMPTS = tuple(_WORDS["firearm_any_prompts"])
UNRELATED_PROMPTS = tuple(_WORDS["unrelated_prompts"])


# Single unrelated prompts judged ONE AT A TIME against the firearm side (relevance.pair_scores): the mean over all of them hides a sword or
# an oil bottle.
UNRELATED_SPECIFIC = UNRELATED_PROMPTS + (
    "a bottle, tube or can of gun oil, lubricant or cleaning product",
    "an ornate sword or dagger in a scabbard, an edged weapon",
    "an advertisement banner or a product ad with a price",
)
# Only for small-arms searches (pistol / rifle / SMG / shotgun): things that are guns of a different kind or merely look like one (B4: a
# Flettner Kolibri
# helicopter, a scale-model tank, an angle grinder, a car exhaust and flashlights passed as an ASh-12 / Kolibri board).
VEHICLE_PROMPTS = tuple(_WORDS["vehicle_prompts"])
# R2: never exempt from the unrelated-picture gate, whatever the picture's text says and on every board (an attachment board too): a
# Flettner Kolibri helicopter on a
# Kolibri board, a UH-1 helicopter on a "UH-1" sight board, a camera case on a lens-name board.
NEVER_EXEMPT = tuple(_WORDS["never_exempt"])
FIREARM_SIDE = tuple(p for p in FIREARM_ANY_PROMPTS if "bayonet" not in p) + ("a gun magazine, a holster or a gun sling", "a bayonet fixed on a rifle")


# (0.26, A4) On an attachment board "is it a gun?" is asked as "is it a gun OR this kind of attachment?": the unrelated check must not throw
# out a thermal scope or a red dot sight.
ATTACHMENT_SIDE = {k: tuple(v) for k, v in _WORDS["attachment_side"].items()}


def gun_prompts(gun: str) -> tuple[str, ...]:
    return (f"a photo of a real {gun} firearm",) + NEGATIVE_GUN_PROMPTS
