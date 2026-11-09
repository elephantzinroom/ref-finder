"""DEVELOPER-ONLY (0.27): train the gun-size detector src/wrf/data/gun_box.onnx from the boxes drawn with tools/label_boxes.py.

    python tools/train_gun_box.py                      # train on 80 %, report the held-out 20 %, train on all, export to tools/box_labels/candidate/
    python tools/train_gun_box.py --write              # the same, and copy the model into src/wrf/data/ when the held-out check reaches the targets
    python tools/train_gun_box.py --epochs 80 --seed 3
    python tools/train_gun_box.py --synthetic 120      # mechanics check on drawn rectangles (no labels needed); never written to src/wrf/data

The model (see src/wrf/gun_box.py): MobileNetV3-Small (torchvision, BSD, ImageNet weights) up to its last feature map (stride 32), a 3x3 conv + a 1x1 conv to 5 numbers per cell
of an 8 x 8 grid (gun-centre logit, offset in the cell, box width, box height). Pictures are squashed to 256 x 256. One gun per picture; "no gun" pictures train the logit to zero.
Augmentation: mirror, a random zoom that keeps the box, brightness / contrast. Everything runs on the CPU. Held-out check: is a gun found (presence), how well does the box overlap
(IoU), and above all the question the app asks: "does the gun cover under 15 % of the frame?" (small-call accuracy).
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
LAB = ROOT / "tools" / "box_labels"
CANDIDATE = LAB / "candidate"
DATA = ROOT / "src" / "wrf" / "data"
MIN_HARD = 100  # fewer hand-boxed hard pictures than this: the held-out check (a fifth of them) is too small to trust
TARGET_PRESENCE = 0.85
TARGET_SMALL_CALL = 0.85


def load_labels(name: str = "user_labels.json") -> list[tuple[Path, list[float] | None]]:
    """[(picture, box or None)] of every label of the file whose picture copy exists: user_labels.json = the hard pictures boxed by hand, easy.json = the clean whole-gun
    pictures boxed automatically as full frame (tools/label_boxes.py)."""
    try:
        labels = json.loads((LAB / name).read_text(encoding="utf-8")).get("labels", {})
    except (OSError, ValueError):
        return []
    return [(LAB / "pictures" / f"{k}.jpg", v.get("box")) for k, v in labels.items() if (LAB / "pictures" / f"{k}.jpg").exists()]


def make_synthetic(n: int, folder: Path, seed: int = 0) -> list[tuple[Path, list[float] | None]]:
    """Drawn pictures for a mechanics check: a long dark bar (the "gun") on a noisy background at a random place and size; every sixth picture has none."""
    from PIL import Image, ImageDraw

    rng = random.Random(seed)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        im = Image.new("RGB", (320, 240), tuple(rng.randint(120, 220) for _ in range(3)))
        d = ImageDraw.Draw(im)
        for _ in range(12):
            x, y = rng.randint(0, 300), rng.randint(0, 220)
            d.ellipse((x, y, x + rng.randint(5, 30), y + rng.randint(5, 30)), fill=tuple(rng.randint(100, 240) for _ in range(3)))
        box = None
        if i % 6:
            w, h = rng.randint(60, 280), rng.randint(14, 50)
            x, y = rng.randint(0, 320 - w), rng.randint(0, 240 - h)
            d.rectangle((x, y, x + w, y + h), fill=(20, 20, 30))
            box = [x / 320, y / 240, (x + w) / 320, (y + h) / 240]
        p = folder / f"s{i}.jpg"
        im.save(p, quality=92)
        out.append((p, box))
    return out


def build_model(pretrained: bool = True):
    import torch
    from torch import nn
    from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

    class GunBox(nn.Module):
        def __init__(self):
            super().__init__()
            backbone = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None)
            self.features = backbone.features  # 576 channels, stride 32
            self.head = nn.Sequential(nn.Conv2d(576, 128, 3, padding=1), nn.ReLU(inplace=True), nn.Conv2d(128, 5, 1))

        def forward(self, x):
            return self.head(self.features(x))

    return GunBox(), torch


class Data:
    def __init__(self, items, size: int, grid: int, augment: bool, rng: random.Random):
        self.items, self.size, self.grid, self.augment, self.rng = items, size, grid, augment, rng
        from PIL import Image

        self.images = []
        for p, box in items:
            with Image.open(p) as im:
                self.images.append(im.convert("RGB").copy())

    def __len__(self) -> int:
        return len(self.items)

    def sample(self, i: int):
        from PIL import Image, ImageEnhance

        from wrf import gun_box

        im, box = self.images[i], self.items[i][1]
        box = list(box) if box else None
        if self.augment:
            if self.rng.random() < 0.5:
                im = im.transpose(Image.FLIP_LEFT_RIGHT)
                if box:
                    box = [1 - box[2], box[1], 1 - box[0], box[3]]
            if self.rng.random() < 0.6:  # a zoom window that still holds the whole box
                w, h = im.size
                lo = [0.0, 0.0, box[2], box[3]] if box else [0.0, 0.0, 0.5, 0.5]
                hi = [box[0], box[1], 1.0, 1.0] if box else [0.5, 0.5, 1.0, 1.0]
                x0, y0 = self.rng.uniform(0, hi[0]), self.rng.uniform(0, hi[1])
                x1, y1 = self.rng.uniform(max(lo[2], x0 + 0.5), 1.0) if max(lo[2], x0 + 0.5) < 1.0 else 1.0, self.rng.uniform(max(lo[3], y0 + 0.5), 1.0) if max(lo[3], y0 + 0.5) < 1.0 else 1.0
                if x1 - x0 > 0.3 and y1 - y0 > 0.3 and (not box or (x0 <= box[0] and y0 <= box[1] and x1 >= box[2] and y1 >= box[3])):
                    im = im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
                    if box:
                        sw, sh = x1 - x0, y1 - y0
                        box = [(box[0] - x0) / sw, (box[1] - y0) / sh, (box[2] - x0) / sw, (box[3] - y0) / sh]
            im = ImageEnhance.Brightness(im).enhance(self.rng.uniform(0.7, 1.3))
            im = ImageEnhance.Contrast(im).enhance(self.rng.uniform(0.8, 1.2))
        x = gun_box.prepare(im)[0]
        target = np.zeros((5, self.grid, self.grid), dtype=np.float32)
        mask = np.zeros((self.grid, self.grid), dtype=np.float32)
        if box:
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            gx, gy = min(self.grid - 1, int(cx * self.grid)), min(self.grid - 1, int(cy * self.grid))
            target[0, gy, gx] = 1.0
            target[1, gy, gx], target[2, gy, gx] = cx * self.grid - gx, cy * self.grid - gy
            target[3, gy, gx], target[4, gy, gx] = box[2] - box[0], box[3] - box[1]
            mask[gy, gx] = 1.0
        return x, target, mask


def batches(data: Data, size: int, shuffle: bool):
    order = list(range(len(data)))
    if shuffle:
        data.rng.shuffle(order)
    for k in range(0, len(order), size):
        part = [data.sample(i) for i in order[k:k + size]]
        yield [np.stack([p[j] for p in part]) for j in range(3)]


def loss_fn(torch, out, target, mask):
    bce = torch.nn.functional.binary_cross_entropy_with_logits(out[:, 0], target[:, 0], pos_weight=torch.tensor(8.0))
    m = mask.unsqueeze(1)
    n = m.sum().clamp(min=1.0)
    sig = torch.sigmoid(out[:, 1:])
    l1 = (torch.abs(sig - target[:, 1:]) * m).sum() / (n * 4)
    wh = (torch.abs(sig[:, 2:] - target[:, 3:]) * m).sum() / (n * 2)
    return bce + 2.0 * l1 + 2.0 * wh


def train(items, epochs: int, seed: int, pretrained: bool = True, log=print):
    from wrf import gun_box

    model, torch = build_model(pretrained)
    torch.manual_seed(seed)
    rng = random.Random(seed)
    data = Data(items, gun_box.SIZE, gun_box.GRID, True, rng)
    opt = torch.optim.AdamW([{"params": model.features.parameters(), "lr": 3e-4}, {"params": model.head.parameters(), "lr": 2e-3}], weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    for epoch in range(epochs):
        model.train()
        total, n = 0.0, 0
        for x, t, m in batches(data, 16, True):
            x, t, m = torch.from_numpy(x), torch.from_numpy(t), torch.from_numpy(m)
            opt.zero_grad()
            loss = loss_fn(torch, model(x), t, m)
            loss.backward()
            opt.step()
            total, n = total + float(loss), n + 1
        sched.step()
        if epoch % 5 == 0 or epoch == epochs - 1:
            log(f"  epoch {epoch + 1}/{epochs}: loss {total / max(n, 1):.4f}")
    model.eval()
    return model, torch


def predict(model, torch, items) -> list:
    from PIL import Image

    from wrf import gun_box

    out = []
    with torch.no_grad():
        for p, _ in items:
            with Image.open(p) as im:
                x = torch.from_numpy(gun_box.prepare(im))
            out.append(model(x).numpy())
    return out


def evaluate(raw: list, items) -> dict:
    """Held-out numbers for a list of model answers: the threshold that gives the best presence accuracy, then IoU, the 15 % call and the area error."""
    from wrf import gun_box

    best = None
    for t in np.arange(0.15, 0.86, 0.05):
        pred = [gun_box.decode(o, float(t)) for o in raw]
        acc = np.mean([(p is not None) == (b is not None) for p, (_, b) in zip(pred, items)])
        if best is None or acc > best[1] + 1e-9:
            best = (float(t), float(acc))
    t = best[0]
    pred = [gun_box.decode(o, t) for o in raw]
    ious, calls, area_err = [], [], []
    for p, (_, b) in zip(pred, items):
        if b is None:
            continue
        truth = gun_box.Box(*b, 1.0)
        ious.append(gun_box.iou(p, truth) if p else 0.0)
        calls.append(((p.area if p else 1.0) < gun_box.ACTION_GUN_MAX) == (truth.area < gun_box.ACTION_GUN_MAX))
        if p:
            area_err.append(abs(p.area - truth.area))
    return {"min_score": round(t, 2), "presence_acc": round(best[1], 3), "mean_iou": round(float(np.mean(ious)), 3) if ious else 0.0,
            "iou_over_half": round(float(np.mean([i >= 0.5 for i in ious])), 3) if ious else 0.0, "small_call_acc": round(float(np.mean(calls)), 3) if calls else 0.0,
            "area_error": round(float(np.mean(area_err)), 3) if area_err else 0.0, "n": len(items), "with_gun": len(ious)}


def export(model, torch, path: Path) -> None:
    from wrf import gun_box

    path.parent.mkdir(parents=True, exist_ok=True)
    dummy = torch.zeros(1, 3, gun_box.SIZE, gun_box.SIZE)
    torch.onnx.export(model, dummy, str(path), input_names=["input"], output_names=["out"], opset_version=17, dynamo=False)


def check_export(model, torch, path: Path) -> float:
    """The ONNX file must answer the same as the torch model; returns the milliseconds one picture takes on the CPU."""
    import onnxruntime as ort

    from wrf import gun_box

    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    x = np.random.default_rng(0).standard_normal((1, 3, gun_box.SIZE, gun_box.SIZE)).astype(np.float32)
    with torch.no_grad():
        want = model(torch.from_numpy(x)).numpy()
    got = sess.run(None, {"input": x})[0]
    assert np.allclose(want, got, atol=1e-3), "the ONNX file does not match the trained model"
    t0 = time.perf_counter()
    for _ in range(20):
        sess.run(None, {"input": x})
    return (time.perf_counter() - t0) / 20 * 1000


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--write", action="store_true", help="copy the model into src/wrf/data when the held-out check reaches the targets")
    ap.add_argument("--synthetic", type=int, default=0, help="train on N drawn pictures instead of the labels (mechanics check)")
    ap.add_argument("--no-pretrained", action="store_true", help="do not load the ImageNet weights (offline mechanics check)")
    args = ap.parse_args()
    import tempfile

    tmp = Path(tempfile.mkdtemp())
    hard = make_synthetic(args.synthetic, tmp, args.seed) if args.synthetic else load_labels()
    easy = [] if args.synthetic else load_labels("easy.json")
    if len(hard) < (20 if args.synthetic else MIN_HARD):
        print(f"Only {len(hard)} hard pictures labelled: label more with `python tools/label_boxes.py` (at least {MIN_HARD}; 150 is the aim).")
        return 1
    rng = random.Random(args.seed)
    order = list(range(len(hard)))
    rng.shuffle(order)
    cut = max(1, len(hard) // 5)
    held = [hard[i] for i in order[:cut]]  # only hand-drawn hard pictures are checked: the automatic easy ones would flatter the numbers
    rest = [hard[i] for i in order[cut:]] + easy
    items = hard + easy
    print(f"{len(hard)} hard pictures by hand ({sum(1 for _, b in hard if b)} with a gun) + {len(easy)} easy ones boxed as full frame; training on {len(rest)}, checking on {len(held)} hard ones")
    model, torch = train(rest, args.epochs, args.seed, not args.no_pretrained)
    held_numbers = evaluate(predict(model, torch, held), held)
    print("held-out:", json.dumps(held_numbers))
    print(f"training on all {len(items)} ...")
    model, torch = train(items, args.epochs, args.seed, not args.no_pretrained)
    out = CANDIDATE / "gun_box.onnx"
    export(model, torch, out)
    ms = check_export(model, torch, out)
    meta = {"min_score": held_numbers["min_score"], "trained_on": len(items), "holdout": held_numbers, "size": 256, "grid": 8}
    (CANDIDATE / "gun_box.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")
    mb = out.stat().st_size / 1e6
    print(f"exported {out} ({mb:.1f} MB, {ms:.0f} ms a picture on this CPU)")
    good = held_numbers["presence_acc"] >= TARGET_PRESENCE and held_numbers["small_call_acc"] >= TARGET_SMALL_CALL
    if args.synthetic:
        print("synthetic run: not written to src/wrf/data")
    elif args.write and good:
        shutil.copy2(out, DATA / "gun_box.onnx")
        shutil.copy2(CANDIDATE / "gun_box.json", DATA / "gun_box.json")
        print(f"written to {DATA} (presence {held_numbers['presence_acc']:.0%}, 15 % call {held_numbers['small_call_acc']:.0%}).")
    elif args.write:
        print(f"NOT written: the held-out check is under the targets (presence {TARGET_PRESENCE:.0%}, 15 % call {TARGET_SMALL_CALL:.0%}). More boxes or more epochs; the files are in {CANDIDATE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
