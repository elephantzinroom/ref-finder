"""The CLIP prompt sets (what each question asks the model). Used by classify.py, which re-exports every name here, so `classify.GAME_PROMPTS`
and the like keep working."""

from __future__ import annotations

# Everything that is NOT the real gun; index 0 of each set is the thing we want.
NEGATIVE_GUN_PROMPTS = (
    "an airsoft gun",
    "a toy gun",
    "a 3D render of a gun",
    "a video game screenshot",
    "a different gun model",
)
# Generic "gun" (not "pistol") so rifles and shotguns are described correctly. A gun lying
# flat and photographed from above shows its side, so that is a side profile; "top" is only
# looking down onto the top of the slide/receiver (sights and rail), e.g. a gun held upright.
ANGLES = {
    # One side prompt: CLIP cannot tell left from right, and two near-identical prompts would
    # split the probability and then be summed, unfairly beating the single-prompt views.
    "side": "a side profile view of a gun, photographed straight on, or a gun lying flat on "
    "its side seen from directly above",
    "front": "a front view of a gun looking straight at the muzzle",
    "rear": "a rear view of a gun looking straight at the back of the gun",
    "top": "a view looking straight down onto the top of the slide or receiver of an upright "
    "gun, seeing the sights and rail",
    "three_quarter": "a three-quarter view of a gun from an angle",
}
# Flat vs oblique, asked on its own (index 1 = oblique). In the 5-way angle softmax the
# three-quarter prompt never won; a direct two-way contrast ranks rifles lying or held at a
# diagonal first and clean flat profiles last (checked by eye on 92 real whole-gun images).
OBLIQUE_PROMPTS = (
    "a gun photographed from the side, perfectly flat, a straight side profile silhouette",
    "a gun photographed from an oblique angle, foreshortened, with the muzzle pointing toward "
    "the camera",
)
CLOSEUP_PROMPTS = ("a close-up photo of part of a gun", "a photo of a whole gun")
WORN_PROMPTS = ("a worn, scratched, used gun", "a clean, new gun")

# Content filter: one softmax over unsafe + safe prompts; `unsafe` = probability mass on the
# unsafe ones. Safe prompts cover what gun searches normally return, so people, hands and
# red or camouflage colours are not mistaken for gore.
UNSAFE_PROMPTS = (
    "a photo with blood",
    "a graphic photo of gore",
    "a photo of a bleeding wound or injury",
    "a photo of a dead body",
    "a photo of a naked person",
    "a pornographic photo",
)
SAFE_PROMPTS = (
    "a product photo of a gun",
    "a photo of a gun on a table",
    "a photo of a person holding a gun",
    "a photo of a soldier with a rifle",
    "a photo of a shooting range",
    "a photo of gun parts and accessories",
)


# Layout: collages, infographics, comparisons and text-heavy images are dropped. `collage`
# = probability mass on the bad prompts (first group) versus ordinary single-gun photos.
COLLAGE_PROMPTS = (
    "a collage of several photos",
    "an infographic with text and diagrams",
    "a side by side comparison of several guns",
    "a photo of many guns arranged together",
    "a screenshot of a web page with a lot of text",
)
SINGLE_PROMPTS = (
    "a photo of one single gun",
    "a product photo of a gun on a plain background",
    "a close-up photo of part of a gun",
    "a photo of a person holding a gun",
)
# Clutter: index 0 is the clean shot; everything else counts as cluttered / lifestyle.
CLUTTER_PROMPTS = (
    "a gun on a plain, clean background",
    "a gun on a cluttered table or floor with gear and accessories",
    "a gun held in a hand",
    "a gun in a holster",
    "a gun in a lifestyle scene with people or scenery",
)


# Blood gets its own, narrower contrast. In the broad unsafe set above the "safe" gun prompts
# swallowed most of the mass (a real red-splatter AR-15 photo scored only 0.05-0.13 there,
# next to harmless vests at 0.04-0.05); against these it scores 0.48-0.75, harmless
# images stay under 0.10.
BLOOD_PROMPTS = (
    "a photo with red blood splatter and stains",
    "a photo of blood on the ground",
)
BLOOD_SAFE_PROMPTS = (
    "a photo of a clean floor",
    "a photo of a gun",
    "a photo of a person",
    "a photo of clothing",
    "a product photo",
)


# Fakes: airsoft, toys, replicas, props. `fake` = probability of the fake prompt versus the
# real one. This is the image layer of the airsoft/replica filter (the text layer is
# blocklist.py); above FAKE_MAX the image is dropped, below it the score only lowers rank.
# Measured on 59 airsoft-search images vs 232 real-gun images: this plain pair was the best
# of 7 formulations (AUC 0.71); bigger prompt groups were biased by their size (AUC 0.58-0.61).
# CLIP simply cannot see most airsoft guns apart from real ones: the text layer does the work.
# 2026-10-22: "a CO2 air pistol replica" was removed. It scored real Makarovs and Walther PPKs 0.85-0.99 (CO2 copies look identical in photos), so
# real pistols were lost; air guns are caught by the text rules (blocked.terms, [blocked.air]).
FAKE_PROMPTS = ("an airsoft gun",)
REAL_PROMPTS = ("a real firearm",)

# Games and renders: 3D renders, game screenshots, promo art. Each side is the MEAN of its
# prompt embeddings (one direction per side), then a 2-way softmax. Measured on 143 game/render
# search images vs 236 real-gun images: AUC 0.91; at 0.9 it caught half of the game images and
# the 11 "real" images it flagged were all renders too. Text rules (blocklist.py) do most work.
GAME_PROMPTS = (
    "a 3D render of a gun",
    "a video game screenshot of a weapon",
    "video game promotional art with a logo",
    "a gun on a black background with large text",
    "a video game weapon render with a logo bar",
    "a 3D gun render on a dark gradient background",
)
UI_PROMPTS = (
    "a video game inventory or weapon stats screen",
    "a game HUD with an ammo counter",
    "a game menu with a weapon icon",
)
GAME_REAL_PROMPTS = (
    "a real photograph of a firearm",
    "a photo of a real gun",
    "a product photo of a real firearm",
)


# Disassembled guns: mean of the "taken apart" prompts against the mean of "complete gun" prompts, 2-way softmax.
DISASSEMBLED_PROMPTS = (
    "a disassembled gun with its parts laid out",
    "a field stripped rifle",
    "gun parts on a table",
)
ASSEMBLED_PROMPTS = (
    "a complete assembled firearm",
    "a photo of a whole gun",
    "a person holding a gun",
    "a gun on a plain background",
)


# Accessories: an accessory on its own (pouch, holster, bayonet, sling, cleaning kit, case, cover, tool) against the gun or a part of it.
# Magazines are NOT accessories: they are on the gun side of the contrast. 2-way softmax of the two prompt means, like the questions above.
ACCESSORY_PROMPTS = (
    "a leather pistol holster",
    "an ammunition pouch or magazine pouch made of canvas or leather",
    "a rifle sling strap",
    "a bayonet with its scabbard",
    "a gun cleaning kit with a cleaning rod and brushes",
    "a padded gun case or a rifle carrying bag",
    "a muzzle cover or a dust cap",
    "a hand tool or a wrench for a gun",
)
GUN_SIDE_PROMPTS = (
    "a photo of a whole gun",
    "a close-up of the metal receiver of a firearm",
    "a gun magazine",
    "a gun barrel and a wooden stock",
    "the parts of a disassembled firearm",
)

# Drawings and scans: a technical drawing, a blueprint or a scanned book / manual page against a photograph of a real gun. These go to Diagrams.
DRAWING_PROMPTS = (
    "a technical drawing of a gun",
    "a line drawing or blueprint of a firearm with dimensions",
    "a scanned page from a book or a manual with printed text",
    "a patent drawing of a gun",
)
PHOTO_PROMPTS = (
    "a photograph of a real gun",
    "a colour photo of a firearm on a table",
    "a gun held in a hand",
)


# The universal gate (relevance.py): is the picture about firearms at all? Firearm side: guns, parts, drawings, manuals, accessories, people
# holding a gun. Unrelated side: things that only share a name or a shop with a gun (electronics, appliances, clothing, medals, other weapons
# and militaria, vehicles, food, people with no gun, buildings). Loose on purpose: only clearly unrelated pictures are dropped.
FIREARM_ANY_PROMPTS = (
    "a photo of a firearm",
    "a close-up of a part of a firearm",
    "a technical drawing or blueprint of a firearm",
    "a page from a gun manual or a gun book",
    "the parts of a disassembled gun",
    "a gun magazine, a bayonet, a holster or a gun sling",
    "a soldier or a person holding a rifle",
    "a museum display of old firearms",
)
UNRELATED_PROMPTS = (
    "an electronic component or a circuit board",
    "a kitchen appliance such as an oven",
    "clothing, a uniform or a hat",
    "a medal, a badge or a coin",
    "a sword, a dagger or a knife",
    "a hand grenade or a bomb",
    "a military helmet",
    "food or a drink",
    "a portrait of a person with no weapon",
    "a car, a tank or an aeroplane",
    "a building or a landscape",
    "furniture or household goods",
    "a mobile phone or a computer",
    "a screenshot of a web page with a price list",
    "a LEGO set or a toy gun made of plastic bricks",
    "a scale model kit or a diorama",
    "a box of cartridges or loose ammunition with no gun",
    "an illustration, cartoon or character art",
    "a map or a screenshot of a website",
)


# Single unrelated prompts judged ONE AT A TIME against the firearm side (relevance.pair_scores): the mean over all of them hides a sword or an oil bottle.
UNRELATED_SPECIFIC = UNRELATED_PROMPTS + (
    "a bottle, tube or can of gun oil, lubricant or cleaning product",
    "an ornate sword or dagger in a scabbard, an edged weapon",
    "an advertisement banner or a product ad with a price",
)
# Only for small-arms searches (pistol / rifle / SMG / shotgun): things that are guns of a different kind or merely look like one (B4: a Flettner Kolibri
# helicopter, a scale-model tank, an angle grinder, a car exhaust and flashlights passed as an ASh-12 / Kolibri board).
VEHICLE_PROMPTS = (
    "a helicopter or an aeroplane",
    "a battle tank or an armoured vehicle",
    "an artillery gun or a howitzer",
    "a warship or a boat",
    "a power tool such as an angle grinder or a drill",
    "a car exhaust pipe or a car part",
    "a flashlight or a torch",
)
# R2: never exempt from the unrelated-picture gate, whatever the picture's text says and on every board (an attachment board too): a Flettner Kolibri helicopter on a
# Kolibri board, a UH-1 helicopter on a "UH-1" sight board, a camera case on a lens-name board.
NEVER_EXEMPT = (
    "a helicopter or an aeroplane",
    "a battle tank or an armoured vehicle",
    "a warship or a boat",
    "a camera or a camera lens on its own",
    "a hard case or a suitcase",
    "a car or a motorcycle",
)
FIREARM_SIDE = tuple(p for p in FIREARM_ANY_PROMPTS if "bayonet" not in p) + ("a gun magazine, a holster or a gun sling", "a bayonet fixed on a rifle")


# (0.26, A4) On an attachment board "is it a gun?" is asked as "is it a gun OR this kind of attachment?": the unrelated check must not throw out a thermal scope or a red dot sight.
ATTACHMENT_SIDE = {
    "optic": ("a rifle scope", "a red dot sight", "a holographic sight", "a thermal imaging scope or a night vision scope", "an optical sight, a prism sight or a magnifier", "a product photo of a riflescope"),
    "suppressor": ("a firearm suppressor or silencer", "a muzzle device, a flash hider or a muzzle brake"),
    "light": ("a weapon light or a tactical flashlight", "a laser sight or an aiming laser"),
    "laser": ("a laser sight or an aiming laser", "a weapon light or a tactical flashlight"),
    "mount": ("a scope mount, a picatinny rail or a sight mount", "a rail section for a rifle"),
    "muzzle": ("a muzzle device, a flash hider or a muzzle brake", "a firearm suppressor or silencer"),
    "stock": ("a rifle stock or a pistol grip", "a handguard or a forend"),
    "grip": ("a vertical foregrip or a pistol grip", "a bipod"),
    "bipod": ("a bipod for a rifle", "a vertical foregrip"),
}


def gun_prompts(gun: str) -> tuple[str, ...]:
    return (f"a photo of a real {gun} firearm",) + NEGATIVE_GUN_PROMPTS
