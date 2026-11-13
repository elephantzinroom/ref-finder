"""Game inventory / weapon-stats screens without a game name (B8): an "ASh-12" board placed a screen with "Автоматы", "АШ-12 | +15", "30/30/261", "6,45 кг".

Two steps, both in the picture itself (nothing here reads the page text, the title rules and the game-title OCR have already run):
1. CLIP: how much the picture looks like "a video game inventory / stats screen, HUD with an ammo counter, a game menu with a weapon icon" against a
   real photograph (`Scores.ui`). It only decides the ORDER in which pictures are read.
2. OCR (the same reader as ocr_games.py, a picture is read once): a picture with at least 2 game-UI signs is dropped. Signs:
   - an ammo counter: three numbers with slashes (30/30/261);
   - an upgrade mark: a name followed by +N (АШ-12 | +15, AK-74 +3);
   - stat words (damage, level, upgrade, durability ... in the region languages): at least 2 different ones (so one "Weight" in a spec table is not a sign); 3 or more count as two signs;
   - a category header (Автоматы, Assault rifles, Sturmgewehre ...) together with a number group (the stats beside it).
A picture with `ui` of config.UI_SURE or more (a game HUD, an item bar) is dropped without reading. Boards with fewer than config.UI_READ_ALL pictures read every picture; bigger ones the config.UI_READ_ALL most UI / render-like. Time is capped like the title OCR.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import numpy as np

from wrf import clip_prompts, config, ocr_games
from wrf.models import ImageRecord

BUDGET_SECONDS = config.GAME_UI_BUDGET_SECONDS
MIN_SIGNS = config.GAME_UI_MIN_SIGNS

AMMO = re.compile(r"(?<![\d/])\d{1,4}\s*/\s*\d{1,4}\s*/\s*\d{1,4}(?![\d/])")
UPGRADE = re.compile(r"[^\W\d_]{2,}[\w\-.]*\s*[|:\[(]?\s*\+\s*\d{1,3}(?!\d)")
NUMBERS = re.compile(r"\d[\d.,]*\s*(?:кг|kg|lb|lbs|%|m|м)?\b")

STAT_WORDS = (
    # en
    "damage", "upgrade", "durability", "fire rate", "firerate", "recoil", "accuracy", "ergonomics", "magazine size", "reload speed", "attachments", "level",
    # ru / uk
    "урон", "уровень", "улучшение", "прочность", "скорострельность", "отдача", "точность", "эргономика", "шкода", "рівень", "покращення", "міцність",
    # de
    "schaden", "stufe", "verbesserung", "haltbarkeit", "feuerrate", "rückstoß", "genauigkeit",
    # cs / sk / pl
    "poškození", "úroveň", "vylepšení", "odolnost", "přesnost", "obrażenia", "poziom", "ulepszenie", "wytrzymałość", "celność",
    # fr / es / it / pt
    "dégâts", "niveau", "amélioration", "précision", "daño", "nivel", "mejora", "precisión", "danni", "livello", "miglioramento", "dano", "nível", "melhoria",
    # tr / others
    "hasar", "seviye", "geliştirme", "hasar", "ダメージ", "レベル", "伤害", "等级", "升级", "데미지", "레벨",
)
HEADERS = (
    "автоматы", "штурмовые винтовки", "пистолеты", "пистолеты-пулеметы", "дробовики", "снайперские винтовки", "пулеметы", "assault rifles", "pistols",
    "submachine guns", "shotguns", "sniper rifles", "machine guns", "sturmgewehre", "pistolen", "maschinenpistolen", "schrotflinten", "scharfschützengewehre",
    "útočné pušky", "pistole", "samopaly", "brokovnice", "karabiny szturmowe", "pistolety", "strzelby", "штурмові гвинтівки", "пістолети", "fusils d'assaut",
    "pistolets", "fusiles de asalto", "pistolas", "fucili d'assalto", "tüfekler", "saldırı tüfekleri",
)


def ui_scores(records: list[ImageRecord], gun: str) -> None:
    """Fill `scores.ui` (0..1) for records that have a CLIP embedding; the others keep 0."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    from wrf import classify

    def unit(group):
        v = classify._encode_text(tuple(group)).mean(axis=0)
        return v / np.linalg.norm(v)

    rows = np.stack([unit(clip_prompts.UI_PROMPTS), unit(clip_prompts.GAME_REAL_PROMPTS)]).astype(np.float32)
    scale = classify.text_bank(gun).logit_scale
    p = classify.softmax(scale * np.stack([r.embedding for r in judged]) @ rows.T)[:, 0]
    for r, v in zip(judged, p):
        r.scores.ui = float(v)


def signs(text: str) -> list[str]:
    """The game-UI signs found in text read out of a picture (see the module text); empty for a normal caption."""
    if not text:
        return []
    low = text.casefold()
    found: list[str] = []
    if AMMO.search(text):
        found.append("ammo counter")
    if UPGRADE.search(text):
        found.append("upgrade mark")
    words = {w for w in STAT_WORDS if w in low}
    if len(words) >= 2:
        found.append("stat words: " + ", ".join(sorted(words)[:3]))
    if len(words) >= 3:
        found.append("many stat words (a stats screen)")
    header = next((h for h in HEADERS if h in low), None)
    if header and len(NUMBERS.findall(text)) >= 2:
        found.append("category header: " + header)
    return found


def split(records: list[ImageRecord], read=ocr_games.read_text, attachment: bool = False) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(kept, dropped): pictures with at least MIN_SIGNS game-UI signs in their text are dropped."""
    sure = [] if attachment else [r for r in records if r.scores.ui >= config.UI_SURE]  # (0.26, A4: on an attachment board the look alone never drops a product photo: it needs game words / UI text read in the picture)
    # a game HUD / inventory look: no reading needed
    for r in sure:
        r.scores.ui_signs = f"looks like a game HUD / inventory screen (CLIP {r.scores.ui:.2f})"
    todo = sorted((r for r in records if r.path is not None and (attachment or r.scores.ui < config.UI_SURE) and (r.scores.ui >= config.UI_READ_MIN or r.scores.game >= config.UI_READ_GAME_MIN)), key=lambda r: -max(r.scores.ui, r.scores.game))
    if len(records) >= config.UI_READ_ALL:
        todo = todo[: config.UI_READ_ALL]
    gone: list[ImageRecord] = list(sure)
    started = time.monotonic()
    for r in todo:
        if time.monotonic() - started > BUDGET_SECONDS:
            break
        found = signs(read(Path(r.path)))
        if len(found) >= MIN_SIGNS:
            r.scores.ui_signs = "; ".join(found)
            gone.append(r)
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone
