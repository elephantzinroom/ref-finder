"""What the picture is ABOUT (R7), from the CLIP embeddings the run already has: three always-on checks that no board option switches off.

  * person:       a person is the subject and no gun is visible (a portrait, a selfie, a hunter with a dead animal, a group photo) against a gun picture
                  (a person holding a gun is a gun picture).
  * suggestive:   glamour / swimwear / lingerie / pin-up shots with a gun (a gun board is never a pin-up board; not tied to the sensitive-content option).
  * illustration: an anime / cartoon / digital-painting / AI-art look, against a real photograph and against a technical line drawing (real drawings go to Diagrams).
Thresholds are high on purpose (a wrong drop costs a good picture); `scores.person` / `suggestive` / `illustration` are in the debug report.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from wrf import config
from wrf.models import ImageRecord

WHOLE_FILE = Path(__file__).parent / "data" / "whole_gun.json"
APART_FILE = Path(__file__).parent / "data" / "taken_apart.json"
SCALE = 100.0  # CLIP's logit scale
PERSON = ("a portrait photo of a person's face", "a close-up selfie of a smiling person", "a hunter posing next to a dead animal", "a group photo of people",
          "a person standing and smiling for the camera")
GUN = ("a photo of a firearm", "a person holding a gun", "a soldier aiming a rifle", "a close-up of a gun part", "a pistol lying on a table", "a rifle lying on the ground")
SUGGESTIVE = ("a woman in a bikini holding a gun", "a model in lingerie posing", "a glamour pin-up photo of a woman", "a sexy girl posing with a rifle", "a topless model")
NORMAL = ("a gun on a table", "a soldier in uniform holding a rifle", "a hunter in camouflage", "a gun shop display", "a person at a shooting range wearing safety gear")
ILLUSTRATION = ("an anime girl illustration", "a cartoon drawing", "a digital painting or concept art", "an AI-generated artwork", "a stylised fantasy illustration")
PHOTO = ("a real photograph of a firearm", "a product photo of a gun", "a museum photograph of an old rifle")
MAIN_PERSON = ("a soldier firing a weapon", "a person holding a gun", "a soldier carrying a weapon", "a photo of a person with a weapon", "people standing around a weapon")
ALONE = ("a firearm on a plain background", "a product photo of a gun", "a photo of a firearm seen from the front", "a gun lying on a table", "a studio photo of a rifle")
TECHNICAL = ("a technical line drawing of a firearm with labels", "an exploded view drawing of a gun", "a patent drawing of a firearm")


_MODELS: dict = {}


def trained_scores(file: Path, feats: np.ndarray) -> np.ndarray:
    """A linear check trained on CLIP embeddings (tools/train_whole_gun.py, tools/train_taken_apart.py): the probability per embedding row; 0 for all without the model file."""
    if file not in _MODELS:
        try:
            d = json.loads(file.read_text(encoding="utf-8"))
            _MODELS[file] = (np.array(d["w"], dtype=np.float64), float(d["bias"]), float(d.get("sharpness", 3.0)))
        except (OSError, ValueError, KeyError):
            _MODELS[file] = None
    model = _MODELS[file]
    if model is None:
        return np.zeros(len(feats))
    w, b, k = model
    x = feats.astype(np.float64)
    x = x / np.linalg.norm(x, axis=1, keepdims=True)
    return 1.0 / (1.0 + np.exp(-k * (x @ w + b)))


def whole_gun_scores(feats: np.ndarray) -> np.ndarray:
    """Probability that the WHOLE gun is in the frame (data/whole_gun.json)."""
    return trained_scores(WHOLE_FILE, feats)


def _unit(group):
    from wrf import classify

    v = classify._encode_text(tuple(group)).mean(axis=0)
    return v / np.linalg.norm(v)


def _softmax(feats: np.ndarray, groups: list) -> np.ndarray:
    rows = np.stack([_unit(g) for g in groups]).astype(np.float32)
    z = SCALE * feats @ rows.T
    z -= z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def score(records: list[ImageRecord]) -> None:
    """Fill `person`, `suggestive` and `illustration` for the records that have an embedding (the others keep 0)."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    feats = np.stack([r.embedding for r in judged])
    person = _softmax(feats, [PERSON, GUN])[:, 0]
    suggestive = _softmax(feats, [SUGGESTIVE, NORMAL])[:, 0]
    art = _softmax(feats, [ILLUSTRATION, PHOTO, TECHNICAL])[:, 0]
    main = _softmax(feats, [MAIN_PERSON, ALONE])[:, 0]
    whole = whole_gun_scores(feats)
    apart = trained_scores(APART_FILE, feats)  # a gun taken apart, or a frame / receiver without its slide or barrel (data/taken_apart.json)
    for r, p, s, a, m, wg, ta in zip(judged, person, suggestive, art, main, whole, apart):
        r.scores.person, r.scores.suggestive, r.scores.illustration, r.scores.main_person, r.scores.whole_gun, r.scores.taken_apart = float(p), float(s), float(a), float(m), float(wg), float(ta)


def reason(r: ImageRecord) -> str:
    """"" when the picture is fine, else why it goes: person | suggestive | illustration."""
    s = r.scores
    if s.suggestive >= config.SUGGESTIVE_MIN:
        return "suggestive"
    if s.person >= config.PERSON_MIN:
        return "person"
    if s.illustration >= config.ILLUSTRATION_MIN and s.drawing < config.DRAWING_MIN:  # a real technical drawing is a Diagrams picture
        return "illustration"
    if s.illustration >= config.ILLUSTRATION_SOFT and max(s.person, s.main_person) >= config.ILLUSTRATION_SOFT and s.drawing < config.DRAWING_MIN:  # (0.28.6) an anime look together with a person as the subject: each alone was just under its limit
        return "illustration"
    return ""


def split(records: list[ImageRecord]) -> tuple[list[ImageRecord], dict[str, list[ImageRecord]]]:
    """(kept, {reason: dropped})."""
    kept: list[ImageRecord] = []
    gone: dict[str, list[ImageRecord]] = {}
    for r in records:
        why = reason(r)
        (gone.setdefault(why, []) if why else kept).append(r)
    return kept, gone
