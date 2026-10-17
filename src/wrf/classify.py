"""CLIP zero-shot scoring: right gun, view angle, close-up, worn (ARCHITECTURE "CLIP prompts").

The model (ViT-B-32, OpenAI weights, MIT) is loaded once per process; text embeddings
are cached per prompt set. `score_features` is pure numpy so it is testable without torch.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from wrf.models import ImageRecord, Scores

# The OpenAI weights were trained with QuickGELU; plain "ViT-B-32" would load them into
# the wrong activation and quietly lose accuracy (open_clip warns about this).
MODEL_NAME = "ViT-B-32-quickgelu"
PRETRAINED = "openai"
BATCH_SIZE = 16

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


def gun_prompts(gun: str) -> tuple[str, ...]:
    return (f"a photo of a real {gun} firearm",) + NEGATIVE_GUN_PROMPTS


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


def score(records: list[ImageRecord], gun: str, batch_size: int = BATCH_SIZE, extra=None) -> list[ImageRecord]:
    """Fill CLIP scores on each record in place (blur and the blurry mark are kept) and return the list.
    `extra(features)` (wear conditions) may return one {name: probability} dict per image, stored in `scores.condition`."""
    if not records:
        return records
    feats = encode_images([Path(r.path) for r in records], batch_size)
    more = extra(feats) if extra else [{} for _ in records]
    for rec, sc, cond, feat in zip(records, score_features(feats, text_bank(gun)), more, feats):
        sc.blur, sc.blurry = rec.scores.blur, rec.scores.blurry
        sc.condition = cond
        rec.scores = sc
        rec.embedding = feat
    return records
