"""The universal gate: every picture, whatever found it, must look like something about firearms (a gun, a part, a drawing, a manual page,
an accessory, a person holding a gun) and not like an unrelated object (electronics, an appliance, clothing, a medal, a sword, a grenade ...).

CLIP scores "unrelated object" against "firearm" two ways: the mean of all unrelated prompts (`Scores.unrelated`, config.UNRELATED_MIN, loose) and each
unrelated prompt on its own (`Scores.unrelated_max`, config.UNRELATED_SURE, very sure only): the mean hid a sword and a bottle of gun oil (0.11 / 0.25).
The gate is not a user switch.
"""

from __future__ import annotations

import numpy as np

from wrf import accessories, config
from wrf.models import ImageRecord


OPTICAL = {"optic", "mount", "light", "laser"}  # attachments that look like a camera or a lens: the camera / case prompts do not count on their boards
CAMERA_CASE = ("a camera or a camera lens on its own", "a hard case or a suitcase")


LOOK_FILE = __import__("pathlib").Path(__file__).parent / "data" / "weapon_look.json"


def look_settings() -> dict:
    """data/weapon_look.json (prompts and thresholds); {"enabled": False} when the file is missing or broken."""
    import json

    try:
        return json.loads(LOOK_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"enabled": False}


def look_scores(records: list[ImageRecord], unit, scale: float) -> None:
    """(0.28.8) `scores.everyday`: against the weapon prompts, the best everyday prompt (a cable, a car, a phone ...). A picture that names the gun is judged too: an RG-6 cable names RG-6."""
    cfg = look_settings()
    judged = [r for r in records if r.embedding is not None]
    if not cfg.get("enabled") or not judged:
        return
    weapon = unit(tuple(cfg["weapon_prompts"]))
    feats = np.stack([r.embedding for r in judged])
    best = np.zeros(len(judged))
    from wrf import classify

    for prompt in cfg["everyday_prompts"]:
        p = classify.softmax(float(cfg.get("scale", scale)) * feats @ np.stack([unit((prompt,)), weapon]).astype(np.float32).T)[:, 0]
        best = np.maximum(best, p)
    for r, v in zip(judged, best):
        r.scores.everyday = float(v)


def pair_scores(records: list[ImageRecord], gun: str, small_arms: bool = False, att_type: str | None = None) -> None:
    """Fill `scores.unrelated_max` for records that have an embedding (the real CLIP scorer); others keep 0. `small_arms`: also the vehicle / tool prompts."""
    judged = [r for r in records if r.embedding is not None]
    if not judged:
        return
    from wrf import classify, clip_prompts

    def unit(group):
        v = classify._encode_text(tuple(group)).mean(axis=0)
        return v / np.linalg.norm(v)

    fire = unit(clip_prompts.FIREARM_SIDE + clip_prompts.ATTACHMENT_SIDE.get(att_type or "", ()))  # (0.26, A4) an attachment board: a gun OR this kind of attachment
    scale = classify.text_bank(gun).logit_scale
    feats = np.stack([r.embedding for r in judged])
    best = np.zeros(len(judged))
    for prompt in clip_prompts.UNRELATED_SPECIFIC + (clip_prompts.VEHICLE_PROMPTS if small_arms else ()):
        p = classify.softmax(scale * feats @ np.stack([unit((prompt,)), fire]).astype(np.float32).T)[:, 0]
        best = np.maximum(best, p)
    for r, v in zip(judged, best):
        r.scores.unrelated_max = float(v)
    if not att_type:  # (0.28.8) gun boards only: an optic or a light looks like electronics
        look_scores(records, unit, scale)
    if att_type in clip_prompts.ATTACHMENT_SIDE:  # the mean-of-all-prompts score again, against firearm-or-attachment
        rows = np.stack([unit(clip_prompts.UNRELATED_PROMPTS), unit(clip_prompts.FIREARM_ANY_PROMPTS + clip_prompts.ATTACHMENT_SIDE[att_type])]).astype(np.float32)
        for r, v in zip(judged, classify.softmax(scale * feats @ rows.T)[:, 0]):
            r.scores.unrelated = float(v)
    never = np.zeros(len(judged))
    for prompt in clip_prompts.NEVER_EXEMPT:  # R2: on every board, attachment boards included (0.20.6: a holographic sight / scope / light looks like a camera lens: not on the board of an optic)
        if att_type in OPTICAL and prompt in CAMERA_CASE:
            continue
        never = np.maximum(never, classify.softmax(scale * feats @ np.stack([unit((prompt,)), fire]).astype(np.float32).T)[:, 0])
    for r, v in zip(judged, never):
        r.scores.never_max = float(v)


def is_unrelated(r: ImageRecord) -> bool:
    return r.scores.unrelated >= config.UNRELATED_MIN or r.scores.unrelated_max >= config.UNRELATED_SURE


def split(records: list[ImageRecord], keys: set[str] | None = None, ambiguous: bool = False, held: list | None = None) -> tuple[list[ImageRecord], list[ImageRecord]]:
    """(related, unrelated). 0.20.6: a picture whose OWN text (title, page address, file name) names the gun is never \"unrelated\" by the mean / single-prompt scores (review pages of
    the SIG516, deactivated M16s, PPSh magazines were dropped that way); what is really not the gun is still removed later by the right-gun checks."""
    from wrf import rivals

    def named(r) -> bool:
        return bool(keys) and rivals.names_ours(rivals.candidate_text(r.candidate), keys)

    def magazine(r) -> bool:  # (0.26, A9) a drum / box magazine named for the gun is never "unrelated", however much a drum looks like a bucket or a barrel
        from wrf import magazines

        return r.scores.magazine >= config.MAGAZINE_MIN and named(r) and magazines.magazine_text(rivals.candidate_text(r.candidate))

    gone = [r for r in records if not accessories.rifle_grenade(r.candidate)
            and not magazine(r)
            and ((is_unrelated(r) and not r.scores.attach and not named(r))  # (an attachment named by its text is not unrelated ...)
                 or r.scores.never_max >= config.UNRELATED_SURE)]  # ... but a helicopter, tank, ship, camera, case or car is, whatever its text says (R2)
    cfg = look_settings()
    if cfg.get("enabled"):  # (0.28.8) the weapon-look gate: whatever the title says, an everyday-looking picture goes
        at = float(cfg["ambiguous_drop_at"] if ambiguous else cfg["drop_at"])
        already = {id(r) for r in gone}
        look = [r for r in records if id(r) not in already and r.scores.everyday >= at and not accessories.rifle_grenade(r.candidate)]
        passed = len(records) - len(gone)
        if look and not ambiguous and passed >= int(cfg["valve_min"]) and len(look) > float(cfg["valve_share"]) * passed:
            for r in look:  # the safety valve: this many drops on a normal name means the gate misjudges real photos; they stay, ranked lower
                r.scores.look_soft = max(r.scores.look_soft, r.scores.everyday)
            if held is not None:
                held.extend(look)
            look = []
        gone += look
    ids = {id(r) for r in gone}
    return [r for r in records if id(r) not in ids], gone
