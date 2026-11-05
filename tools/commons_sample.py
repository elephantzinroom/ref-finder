r"""DEVELOPER-ONLY (0.24.1): 30 random Commons pictures that were on test boards, copied (1200 px copies, one request a second, the app's User-Agent) into a folder with an index,
so a person can check by eye whether they show the right gun.

    python tools/commons_sample.py <folder with run folders, e.g. tests/panel/query_budget/max_api> <output folder> [--n 30] [--seed 1]

Every *_sources.csv under the first folder is read; rows whose domain is commons.wikimedia.org are the pool. The index (index.md) lists number, gun, section, title and the Commons page."""

from __future__ import annotations

import argparse
import csv
import random
import sys
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import config  # noqa: E402


def pool(root: Path) -> list[dict]:
    rows = []
    for f in sorted(root.rglob("*_sources.csv")):
        gun = f.parent.name
        with open(f, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if (r.get("domain") or "") == "commons.wikimedia.org" and r.get("image_url"):
                    rows.append({**r, "gun": gun})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("out")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    rows = pool(Path(args.root))
    random.Random(args.seed).shuffle(rows)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"# Commons pictures from test boards: are they the right gun? ({min(args.n, len(rows))} of {len(rows)}, random, seed {args.seed})", "",
             "| # | file | gun searched | section | title | Commons page |", "|---|---|---|---|---|---|"]
    n = 0
    with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=30, follow_redirects=True) as client:
        for r in rows:
            if n >= args.n:
                break
            name = unquote(Path(urlparse(r["image_url"]).path).name)
            url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + quote(name) + "?width=1200"
            try:
                resp = client.get(url)
                if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("image/"):
                    continue
            except httpx.HTTPError:
                continue
            n += 1
            fname = f"{n:02d}_{r['gun']}_{r['section']}{Path(name).suffix.lower() if Path(name).suffix.lower() in ('.jpg', '.jpeg', '.png') else '.jpg'}"
            (out / fname).write_bytes(resp.content)
            title = (r.get("label") or name).replace("|", "/")[:70]
            lines.append(f"| {n} | {fname} | {r['gun']} | {r['section']} | {title} | {r['page_url']} |")
            time.sleep(1.0)
    (out / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{n} pictures of a pool of {len(rows)} in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
