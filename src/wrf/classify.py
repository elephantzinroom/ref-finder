"""CLIP zero-shot scoring: right gun, view angle, close-up, worn (ARCHITECTURE "CLIP prompts").

The model (ViT-B-32, OpenAI weights, MIT) is loaded once per process; text embeddings
are cached per prompt set. `score_features` is pure numpy so it is testable without torch.
"""

from __future__ import annotations

from wrf import config

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from wrf.models import ImageRecord, Scores

# The OpenAI weights were trained with QuickGELU; plain "ViT-B-32" would load them into
# the wrong activation and quietly lose accuracy (open_clip warns about this).
MODEL_NAME = "ViT-B-32-quickgelu"
PRETRAINED = "openai"
BATCH_SIZE = config.CLASSIFY_BATCH_SIZE

from wrf.clip_prompts import (  # noqa: F401  (re-exported: other modules and tests use classify.<PROMPTS>)
    NEGATIVE_GUN_PROMPTS,
    ANGLES,
    OBLIQUE_PROMPTS,
    CLOSEUP_PROMPTS,
    WORN_PROMPTS,
    UNSAFE_PROMPTS,
    SAFE_PROMPTS,
    COLLAGE_PROMPTS,
    SINGLE_PROMPTS,
    CLUTTER_PROMPTS,
    BLOOD_PROMPTS,
    BLOOD_SAFE_PROMPTS,
    FAKE_PROMPTS,
    REAL_PROMPTS,
    GAME_PROMPTS,
    GAME_REAL_PROMPTS,
    DISASSEMBLED_PROMPTS,
    ASSEMBLED_PROMPTS,
    ACCESSORY_PROMPTS,
    FIREARM_ANY_PROMPTS,
    UNRELATED_PROMPTS,
    GUN_SIDE_PROMPTS,
    DRAWING_PROMPTS,
    PHOTO_PROMPTS,
    gun_prompts,
)


@dataclass
class TextBank:
    """Normalised text embeddings, one (n_prompts, dim) array per question."""

    right_gun: np.ndarray
    angle: np.ndarray  # rows follow list(ANGLES)
    closeup: np.ndarray
    worn: np.ndarray
    logit_scale: float = 100.0
    safety: np.ndarray | None = None  # rows: UNSAFE_PROMPTS then SAFE_PROMPTS
    n_unsafe: int = 0
    layout: np.ndarray | None = None  # rows: COLLAGE_PROMPTS then SINGLE_PROMPTS
    n_collage: int = 0
    clutter: np.ndarray | None = None  # rows: CLUTTER_PROMPTS
    blood: np.ndarray | None = None  # rows: BLOOD_PROMPTS then BLOOD_SAFE_PROMPTS
    n_blood: int = 0
    oblique: np.ndarray | None = None  # rows: OBLIQUE_PROMPTS (flat, oblique)
    fake: np.ndarray | None = None  # rows: FAKE_PROMPTS then REAL_PROMPTS
    n_fake: int = 0
    game: np.ndarray | None = None  # rows: mean game direction, mean real direction
    disassembled: np.ndarray | None = None  # rows: mean taken-apart direction, mean complete-gun direction
    accessory: np.ndarray | None = None  # rows: mean accessory direction, mean gun-or-part direction
    drawing: np.ndarray | None = None  # rows: mean drawing / scan direction, mean photograph direction
    unrelated: np.ndarray | None = None  # rows: mean unrelated-object direction, mean firearm direction
    rivals: np.ndarray | None = None  # rows: the searched gun, then named rival guns (rivals.py): the gun must win against them


def softmax(logits: np.ndarray) -> np.ndarray:
    z = logits - logits.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def score_features(image_feats: np.ndarray, bank: TextBank) -> list[Scores]:
    """Image embeddings (N, dim, L2-normalised) -> one Scores per image, values in [0, 1].

    Each question is a softmax over its own prompt set, so scores are "this prompt vs
    its alternatives", not absolute similarity. `blur` is left at 0 (set by checks).
    """
    s = bank.logit_scale
    p_gun = softmax(s * image_feats @ bank.right_gun.T)[:, 0]
    p_angle = softmax(s * image_feats @ bank.angle.T)
    p_close = softmax(s * image_feats @ bank.closeup.T)[:, 0]
    p_worn = softmax(s * image_feats @ bank.worn.T)[:, 0]
    n = len(image_feats)
    p_unsafe = np.zeros(n)
    if bank.safety is not None and n:
        p_unsafe = softmax(s * image_feats @ bank.safety.T)[:, : bank.n_unsafe].sum(axis=1)
    p_blood = np.zeros(n)
    if bank.blood is not None and n:
        p_blood = softmax(s * image_feats @ bank.blood.T)[:, : bank.n_blood].sum(axis=1)
    p_fake = np.zeros(n)
    if bank.fake is not None and n:
        p_fake = softmax(s * image_feats @ bank.fake.T)[:, : bank.n_fake].sum(axis=1)
    p_game = np.zeros(n)
    if bank.game is not None and n:
        p_game = softmax(s * image_feats @ bank.game.T)[:, 0]
    p_accessory = np.zeros(n)
    if bank.accessory is not None and n:
        p_accessory = softmax(s * image_feats @ bank.accessory.T)[:, 0]
    p_unrelated = np.zeros(n)
    if bank.unrelated is not None and n:
        p_unrelated = softmax(s * image_feats @ bank.unrelated.T)[:, 0]
    p_drawing = np.zeros(n)
    if bank.drawing is not None and n:
        p_drawing = softmax(s * image_feats @ bank.drawing.T)[:, 0]
    p_disassembled = np.zeros(n)
    if bank.disassembled is not None and n:
        p_disassembled = softmax(s * image_feats @ bank.disassembled.T)[:, 0]
    p_oblique = np.zeros(n)
    if bank.oblique is not None and n:
        p_oblique = softmax(s * image_feats @ bank.oblique.T)[:, 1]
    p_rival = np.zeros(n)  # margin of the searched gun over the best rival (logit units); 0 = not scored
    if bank.rivals is not None and n:
        sims = image_feats @ bank.rivals.T
        p_rival = s * (sims[:, 0] - sims[:, 1:].max(axis=1))
    p_collage = np.zeros(n)
    if bank.layout is not None and n:
        p_collage = softmax(s * image_feats @ bank.layout.T)[:, : bank.n_collage].sum(axis=1)
    p_clutter = np.zeros(n)
    if bank.clutter is not None and n:
        p_clutter = 1.0 - softmax(s * image_feats @ bank.clutter.T)[:, 0]
    names = list(ANGLES)
    return [
        Scores(
            right_gun=float(p_gun[i]),
            angle={n_: float(p_angle[i, j]) for j, n_ in enumerate(names)},
            closeup=float(p_close[i]),
            worn=float(p_worn[i]),
            unsafe=float(p_unsafe[i]),
            blood=float(p_blood[i]),
            oblique=float(p_oblique[i]),
            fake=float(p_fake[i]),
            game=float(p_game[i]),
            disassembled=float(p_disassembled[i]),
            accessory=float(p_accessory[i]),
            unrelated=float(p_unrelated[i]),
            drawing=float(p_drawing[i]),
            collage=float(p_collage[i]),
            clutter=float(p_clutter[i]),
            rival=float(p_rival[i]),
        )
        for i in range(len(image_feats))
    ]


@lru_cache(maxsize=1)
def _onnx():
    """The onnxruntime CLIP when its files are on disk (models/clip), else None (then torch + open_clip are used).
    WRF_CLIP_BACKEND=torch forces torch; WRF_CLIP_VARIANT=_int8 picks the quantised files (tests / size experiments)."""
    import os

    from wrf import clip_onnx

    if os.environ.get("WRF_CLIP_BACKEND") == "torch" or not clip_onnx.available():
        return None
    return clip_onnx.ClipOnnx(variant=os.environ.get("WRF_CLIP_VARIANT", ""))


@lru_cache(maxsize=1)
def _load_model():
    """Load CLIP once per process (first call downloads the weights if not cached)."""
    import open_clip

    # Gradient tracking is a per-thread setting, so it is switched off inside each encode
    # call below (the window runs every search on a fresh worker thread).
    model, _, preprocess = open_clip.create_model_and_transforms(MODEL_NAME, pretrained=PRETRAINED)
    model.eval()
    return model, preprocess, open_clip.get_tokenizer(MODEL_NAME)


def _encode_text(prompts: tuple[str, ...]) -> np.ndarray:
    if _onnx() is not None:
        return _onnx().encode_text(prompts)
    import torch

    model, _, tokenizer = _load_model()
    with torch.no_grad():
        feats = model.encode_text(tokenizer(list(prompts)))
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy().astype(np.float32)


def _rival_rows(gun: str) -> np.ndarray | None:
    """Unit vectors: the searched gun first, then each rival gun (None for "gun" alone: a condition search of any gun)."""
    if gun == "gun":
        return None
    from wrf import rivals

    names = rivals.pick(gun)
    if not names:
        return None
    return _encode_text((gun_prompts(gun)[0],) + tuple(f"a photo of a real {n} firearm" for n in names))


def _mean_pair(a: tuple[str, ...], b: tuple[str, ...]) -> np.ndarray:
    """Two unit vectors: the mean embedding of each prompt group."""
    rows = []
    for group in (a, b):
        v = _encode_text(group).mean(axis=0)
        rows.append(v / np.linalg.norm(v))
    return np.stack(rows).astype(np.float32)


@lru_cache(maxsize=32)
def text_bank(gun: str) -> TextBank:
    """Text embeddings for one gun name (cached, so repeat runs/queries cost nothing)."""
    logit_scale = _onnx().logit_scale if _onnx() is not None else float(_load_model()[0].logit_scale.exp().item())
    return TextBank(
        right_gun=_encode_text(gun_prompts(gun)),
        angle=_encode_text(tuple(ANGLES.values())),
        closeup=_encode_text(CLOSEUP_PROMPTS),
        worn=_encode_text(WORN_PROMPTS),
        logit_scale=logit_scale,
        safety=_encode_text(UNSAFE_PROMPTS + SAFE_PROMPTS),
        n_unsafe=len(UNSAFE_PROMPTS),
        blood=_encode_text(BLOOD_PROMPTS + BLOOD_SAFE_PROMPTS),
        n_blood=len(BLOOD_PROMPTS),
        oblique=_encode_text(OBLIQUE_PROMPTS),
        fake=_encode_text(FAKE_PROMPTS + REAL_PROMPTS),
        n_fake=len(FAKE_PROMPTS),
        game=_mean_pair(GAME_PROMPTS, GAME_REAL_PROMPTS),
        disassembled=_mean_pair(DISASSEMBLED_PROMPTS, ASSEMBLED_PROMPTS),
        accessory=_mean_pair(ACCESSORY_PROMPTS, GUN_SIDE_PROMPTS),
        unrelated=_mean_pair(UNRELATED_PROMPTS, FIREARM_ANY_PROMPTS),
        drawing=_mean_pair(DRAWING_PROMPTS, PHOTO_PROMPTS),
        layout=_encode_text(COLLAGE_PROMPTS + SINGLE_PROMPTS),
        n_collage=len(COLLAGE_PROMPTS),
        clutter=_encode_text(CLUTTER_PROMPTS),
        rivals=_rival_rows(gun),
    )


def encode_images(paths: list[Path], batch_size: int = BATCH_SIZE) -> np.ndarray:
    """CLIP image embeddings (N, dim), L2-normalised, batched on CPU."""
    if _onnx() is not None:
        out = [_onnx().encode_image_arrays(np.stack([_onnx().preprocess(p) for p in paths[i : i + batch_size]]))
               for i in range(0, len(paths), batch_size)]
        return np.concatenate(out) if out else np.zeros((0, 512), dtype=np.float32)
    import torch
    from PIL import Image

    model, preprocess, _ = _load_model()
    out = []
    for start in range(0, len(paths), batch_size):
        batch = []
        for p in paths[start : start + batch_size]:
            with Image.open(p) as im:
                batch.append(preprocess(im.convert("RGB")))
        with torch.no_grad():
            feats = model.encode_image(torch.stack(batch))
            feats = feats / feats.norm(dim=-1, keepdim=True)
        out.append(feats.cpu().numpy().astype(np.float32))
    return np.concatenate(out) if out else np.zeros((0, 512), dtype=np.float32)


def _encode_each(records: list[ImageRecord], batch_size: int) -> tuple[list[ImageRecord], np.ndarray]:
    """The records that can be encoded one by one (the others are logged and dropped), with their embeddings."""
    from wrf import trace

    good, parts = [], []
    for r in records:
        try:
            parts.append(encode_images([Path(r.path)], batch_size))
            good.append(r)
        except Exception as exc:
            trace.current().log(f"picture dropped (could not be processed: {type(exc).__name__}): {r.candidate.image_url}")
    return good, (np.concatenate(parts) if parts else np.zeros((0, 512), dtype=np.float32))


def score(records: list[ImageRecord], gun: str, batch_size: int = BATCH_SIZE, extra=None) -> list[ImageRecord]:
    """Fill CLIP scores on each record in place (blur and the blurry mark are kept) and return the list.
    `extra(features)` (wear conditions) may return one {name: probability} dict per image, stored in `scores.condition`."""
    if not records:
        return records
    try:
        feats = encode_images([Path(r.path) for r in records], batch_size)
    except Exception:  # one bad picture must not stop the run: find it, drop it, log its address
        records, feats = _encode_each(records, batch_size)
        if not records:
            return records
    more = extra(feats) if extra else [{} for _ in records]
    for rec, sc, cond, feat in zip(records, score_features(feats, text_bank(gun)), more, feats):
        sc.blur, sc.blurry, sc.small = rec.scores.blur, rec.scores.blurry, rec.scores.small
        sc.condition = cond
        rec.scores = sc
        rec.embedding = feat
    return records
