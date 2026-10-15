"""Generate the synthetic test images and manifest.json in tests/fixtures/.

Run once (output is committed):  python tests/make_fixtures.py
Everything is drawn with Pillow from fixed seeds, so no copyrighted photos are used
and re-running gives the same pictures. The `expect` block in the manifest records what
later pipeline stages (checks, dedupe) should conclude about each image.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).parent / "fixtures"
GUN = "Glock 17"


def draw_scene(size: tuple[int, int], seed: int) -> Image.Image:
    """A busy but cheap-to-compress scene: crisp lines and blocks on a gradient."""
    rng = random.Random(seed)
    w, h = size
    img = Image.new("RGB", size)
    d = ImageDraw.Draw(img)
    base = [rng.randint(40, 200) for _ in range(3)]
    for y in range(h):
        k = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(c * (0.6 + 0.4 * k)) for c in base))
    for _ in range(40):
        x0, y0 = rng.randint(0, w), rng.randint(0, h)
        x1, y1 = x0 + rng.randint(20, w // 4), y0 + rng.randint(10, h // 4)
        d.rectangle([x0, y0, x1, y1], fill=tuple(rng.randint(0, 255) for _ in range(3)))
    for _ in range(120):
        d.line(
            [(rng.randint(0, w), rng.randint(0, h)), (rng.randint(0, w), rng.randint(0, h))],
            fill=tuple(rng.randint(0, 255) for _ in range(3)),
            width=rng.randint(1, 3),
        )
    return img


def save(img: Image.Image, name: str, quality: int = 85) -> None:
    img.save(OUT / name, "JPEG", quality=quality)


ANGLE_KEYS = ("side", "front", "rear", "top", "three_quarter")

# Stand-in "CLIP" scores for the offline fixtures run. Real CLIP rightly says synthetic
# shapes are not a Glock, so `wrf --provider fixtures` uses these instead (see
# providers/fixtures.py). Anything not listed gets a generic right-gun, three-quarter score.
CLIP = {
    "side_a.jpg": {"side": 0.85},
    "side_b.jpg": {"side": 0.70},
    "front.jpg": {"front": 0.80},
    "top.jpg": {"top": 0.75},
    "angle.jpg": {"three_quarter": 0.80},
    "other.jpg": {"three_quarter": 0.60, "_right_gun": 0.10},  # wrong gun: must be dropped
    "closeup.jpg": {"three_quarter": 0.30, "_closeup": 0.90},
    "worn.jpg": {"three_quarter": 0.30, "_worn": 0.80},
    # Content filter: looks like any other sharp image, but its stand-in score says unsafe.
    "flagged.jpg": {"three_quarter": 0.70, "_unsafe": 0.95},
    # Layout filter: a collage / infographic / multi-gun comparison (dropped, not placed).
    "collage.jpg": {"three_quarter": 0.70, "_collage": 0.90},
    # Cluttered shot: ranks below the clean one in the same section.
    "top.jpg": {"top": 0.75, "_clutter": 0.80},
    # Image layer of the airsoft/toy filter: looks fake to CLIP.
    "fake_look.jpg": {"three_quarter": 0.70, "_fake": 0.95},
}


def clip_scores(file: str) -> dict:
    spec = CLIP.get(file, {"three_quarter": 0.70})
    angle = {k: 0.0 for k in ANGLE_KEYS}
    angle.update({k: v for k, v in spec.items() if k in ANGLE_KEYS})
    return {
        "right_gun": spec.get("_right_gun", 0.90),
        "angle": angle,
        "closeup": spec.get("_closeup", 0.05),
        "worn": spec.get("_worn", 0.05),
        "unsafe": spec.get("_unsafe", 0.0),
        "collage": spec.get("_collage", 0.0),
        "fake": spec.get("_fake", 0.0),
        "clutter": spec.get("_clutter", 0.10),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    entries: list[dict] = []

    def add(file, domain, page, size, expect, claimed=None, title=""):
        w, h = claimed or size
        entry = {
            "file": file,
            "domain": domain,
            "page_url": f"https://{domain}/{Path(file).stem}",
            "width": w,
            "height": h,
            "expect": expect,
            "clip": clip_scores(file),
        }
        if title:
            entry["title"] = title
        entries.append(entry)

    sharp = {
        "side_a.jpg": ("smugmug.com", (1600, 1000), 1),
        "side_b.jpg": ("rockislandauction.com", (1500, 900), 2),
        "front.jpg": ("forum.example", (1400, 1000), 3),
        "top.jpg": ("forum.example", (1300, 800), 4),
        "angle.jpg": ("gunsite.example", (1800, 1200), 5),
        "closeup.jpg": ("smugmug.com", (1400, 1400), 6),
        "worn.jpg": ("rockislandauction.com", (1600, 1000), 7),
        "other.jpg": ("gunsite.example", (1500, 1000), 8),
    }
    for name, (domain, size, seed) in sharp.items():
        save(draw_scene(size, seed), name)
        add(name, domain, None, size, {"keep": True})

    # Passes every quality check; dropped later by the content filter via its manifest score.
    save(draw_scene((1400, 900), 13), "flagged.jpg")
    add("flagged.jpg", "gunsite.example", None, (1400, 900), {"keep": True, "unsafe": True})
    save(draw_scene((1500, 1000), 14), "collage.jpg")
    add("collage.jpg", "gunsite.example", None, (1500, 1000), {"keep": True, "collage": True})

    # Hard filters. The first two are dropped by the text layer before download, the third by
    # the image layer (stand-in `fake` score). All three would otherwise pass every check.
    save(draw_scene((1500, 1000), 15), "stock_site.jpg")
    add("stock_site.jpg", "shutterstock.com", None, (1500, 1000), {"keep": True, "blocked": "stock"})
    save(draw_scene((1500, 1000), 16), "airsoft_titled.jpg")
    add("airsoft_titled.jpg", "gunsite.example", None, (1500, 1000),
        {"keep": True, "blocked": "airsoft_text"}, title="M4A1 Airsoft AEG replica rifle")
    save(draw_scene((1500, 1000), 17), "fake_look.jpg")
    add("fake_look.jpg", "gunsite.example", None, (1500, 1000), {"keep": True, "fake": True})

    # Too small: long side under MIN_LONG_SIDE (1200).
    for name, size, seed in [("small_a.jpg", (640, 400), 9), ("small_b.jpg", (800, 500), 10)]:
        save(draw_scene(size, seed), name)
        add(name, "forum.example", None, size, {"drop": "small"})

    # Blurry: big enough but heavily blurred.
    for name, size, seed in [("blurry_a.jpg", (1600, 1000), 11), ("blurry_b.jpg", (1400, 900), 12)]:
        draw_scene(size, seed).filter(ImageFilter.GaussianBlur(14)).save(OUT / name, "JPEG", quality=85)
        add(name, "gunsite.example", None, size, {"drop": "blurry"})

    # Duplicates of images above (same picture, other host / size / quality).
    base = draw_scene((1600, 1000), 1)
    save(base, "dup_exact.jpg")
    add("dup_exact.jpg", "pinterest.com", None, (1600, 1000), {"duplicate_of": "side_a.jpg", "keep": False})
    resized = draw_scene((1500, 900), 2).resize((1250, 750), Image.LANCZOS)
    save(resized, "dup_resized.jpg")
    add("dup_resized.jpg", "pinterest.com", None, (1250, 750), {"duplicate_of": "side_b.jpg", "keep": False})
    save(draw_scene((1800, 1200), 5), "dup_lowq.jpg", quality=35)
    add("dup_lowq.jpg", "wikimedia.org", None, (1800, 1200), {"duplicate_of": "angle.jpg", "keep": False})

    # Broken: not a decodable image.
    (OUT / "broken.jpg").write_bytes(b"\xff\xd8\xff\xe0 this is not really a jpeg")
    add("broken.jpg", "forum.example", None, (1600, 1000), {"drop": "broken"})

    manifest = {"gun": GUN, "images": entries}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {len(entries)} images + manifest.json to {OUT}")


if __name__ == "__main__":
    main()
