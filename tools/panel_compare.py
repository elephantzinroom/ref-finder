r"""DEVELOPER-ONLY (0.21.1, item 29): the before / after comparison of two test-panel runs, one block per gun.

    python tools\panel_compare.py 0.21.0 0.21.1        # reads tests\panel\baseline-0.21.0\<gun>\ and tests\panel\0.21.1\<gun>\, writes tests\panel\compare_0.21.0_vs_0.21.1.md

Per gun: the board size and the section counts before -> after, the drop reasons that changed (the rows of the summary's funnel), 10 pictures that are new on the board and 10 that
left it (with their page address and the reason they left), the run time and every site that hit its limit.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROW = re.compile(r"^(?P<label>\S.*?)\s{2,}(?P<n>\d+)(?:\s+(?P<d>[+-]\d+))?\s*$")


def _find(folder: Path, suffix: str) -> Path | None:
    files = sorted(folder.glob(f"*{suffix}"))
    return files[-1] if files else None


def funnel(folder: Path) -> tuple[dict[str, int], dict[str, int]]:
    """({row label: number left}, {row label: how many it dropped (a "+" row counts as negative)}) from the summary."""
    f = _find(folder, "_summary.txt")
    left, drops = {}, {}
    if f is None:
        return left, drops
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        m = ROW.match(line.rstrip())
        if m:
            left[m["label"]] = int(m["n"])
            if m["d"] is not None:
                drops[m["label"]] = -int(m["d"])
    return left, drops


def board(folder: Path) -> list[dict]:
    f = _find(folder, "_sources.csv")
    if f is None:
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        return [r for r in csv.DictReader(fh) if not r["file"].startswith("extra")]


def debug_rows(folder: Path) -> dict[str, dict]:
    f = _find(folder, "_debug.csv")
    if f is None:
        return {}
    with open(f, encoding="utf-8-sig", newline="") as fh:
        return {r["image_url"]: r for r in csv.DictReader(fh)}


def summary_lines(folder: Path) -> dict:
    f = _find(folder, "_summary.txt")
    text = f.read_text(encoding="utf-8", errors="replace") if f else ""
    total = re.search(r"\(total (\d+) s\)", text)
    limits = re.search(r"^Sites limited or skipped in this run: (.*)$", text, re.M)
    return {"seconds": int(total.group(1)) if total else None, "limits": limits.group(1) if limits else ""}


def same_picture(row: dict) -> str:
    """One key for a picture: its file name on its page (so a thumbnail turned original, or a moved picture, is the same one)."""
    from urllib.parse import unquote, urlparse

    name = unquote(urlparse(row["image_url"]).path).rsplit("/", 1)[-1].lower()
    name = re.sub(r"^\d+px-", "", name)
    return f"{row['page_url'] or ''}|{name}"


def native_of(folder: Path) -> str:
    f = _find(folder, "_summary.txt")
    m = re.search(r"Native share: (\d+) of (\d+) pictures", f.read_text(encoding="utf-8", errors="replace")) if f else None
    return f"{m.group(1)} of {m.group(2)}" if m else "-"


def baseline_folder(root: Path, old: str, slug: str) -> Path | None:
    base = root / f"baseline-{old}"
    if not base.is_dir() and (root / old).is_dir():
        base = root / old  # (an earlier panel run: tests/panel/0.21.1)
    for name in (slug, slug + "-user"):
        if (base / name).is_dir():
            return base / name
    near = sorted(p for p in base.glob(slug.split("-type-")[0] + "*") if p.is_dir()) if base.is_dir() else []
    return next((p for p in near if p.name.startswith(slug)), None)


def sections(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        out[r["section"]] = out.get(r["section"], 0) + 1
    return out


def block(name: str, old: Path | None, new: Path, stats: dict) -> list[str]:
    out = [f"## {name}", ""]
    nb = board(new)
    ob = board(old) if old else []
    out.append(f"- Board: **{len(ob) if old else '?'} -> {len(nb)}**" + ("" if old else " (no baseline run of this gun)"))
    so, sn = sections(ob), sections(nb)
    out.append("- Sections: " + ", ".join(f"{k} {so.get(k, 0)} -> {sn.get(k, 0)}" for k in sorted(set(so) | set(sn))))
    lo, do = funnel(old) if old else ({}, {})
    ln, dn = funnel(new)
    changed = [(k, do.get(k, 0), dn.get(k, 0)) for k in dict.fromkeys([*do, *dn]) if do.get(k, 0) != dn.get(k, 0)]
    out.append("- Drop reasons that changed (dropped before -> after):")
    out += [f"  - {k}: {a} -> {b}" for k, a, b in changed] or ["  - none"]
    ou, nu = {r["image_url"]: r for r in ob}, {r["image_url"]: r for r in nb}
    okeys, nkeys = {same_picture(r): r for r in ob}, {same_picture(r): r for r in nb}  # (a picture that only changed address or section is the same picture)
    moved = [k for k in okeys if k in nkeys and okeys[k]["section"] != nkeys[k]["section"]]
    new_all = [r for k, r in nkeys.items() if k not in okeys]
    gone_all = [r for k, r in okeys.items() if k not in nkeys]
    new_only = sorted(new_all, key=lambda r: (r["section"], int(r["rank"] or 0)))[:10]
    gone = sorted(gone_all, key=lambda r: (r["section"], int(r["rank"] or 0)))[:10]
    dbg = debug_rows(new)
    out.append(f"- Moved to another section (still on the board): {len(moved)}")
    out.append(f"- New on the board ({len(new_all)} in all; the first 10):")
    out += [f"  - {r['section']} #{r['rank']}: {r['page_url'] or r['image_url']}" for r in new_only] or ["  - none"]
    out.append(f"- Left the board ({len(gone_all)} in all, moves not counted; the first 10), and why:")
    for r in gone:
        d = dbg.get(r["image_url"])
        why = (d.get("deciding_rule") or d.get("final_section") or "not found again in this run") if d else "not found again in this run (the searches vary)"
        out.append(f"  - {r['section']} #{r['rank']}: {r['page_url'] or r['image_url']} - {why}")
    if not gone:
        out.append("  - none")
    nat_o, nat_n = native_of(old) if old else "-", native_of(new)
    out.append(f"- Native share (pictures from the gun's home-country sites): {nat_o} -> {nat_n}")
    so_, sn_ = summary_lines(old) if old else {"seconds": None, "limits": ""}, summary_lines(new)
    out.append(f"- Run time: {so_['seconds']} s -> {sn_['seconds']} s (wall clock of this run: {stats.get('seconds', '?')} s" + (f", peak memory {stats['peak_mb']} MB, board file {stats['pur_mb']} MB" if stats.get("peak_mb") else "") + ")")
    out.append(f"- Sites that hit their limit: before: {so_['limits'] or 'none'}; after: {sn_['limits'] or 'none'}" + (f"; NOTE: {stats['note']}" if stats.get("note") else ""))
    out.append("")
    return out


def write(root: Path, old: str, new: str) -> Path:
    stats = {}
    f = root / new / "run_stats.json"
    if f.exists():
        stats = json.loads(f.read_text(encoding="utf-8"))
    lines = [f"# Test panel: {old} vs {new}", "",
             "Search results vary by about 10 % between runs on different days (engines, sites and the search order change), so small changes are noise. The 'before' boards of",
             "m7, SIG516, m16, EXPS3 and PPSh-41 are runs of the 0.21.0 build; the user's own debug files are in the folders ending in -user.", ""]
    names = {}
    for d in sorted(p for p in (root / new).iterdir() if p.is_dir()):
        names[d.name] = d
    slug_to_name = {}
    try:
        import panel

        slug_to_name = {panel.slug(g): g for g in panel.GUNS}
    except Exception:
        pass
    for slug, d in names.items():
        lines += block(slug_to_name.get(slug, slug), baseline_folder(root, old, slug), d, next((v for k, v in stats.items() if re.sub(r"[^a-z0-9]+", "-", k.lower()).strip("-") == slug), {}))
    out = root / f"compare_{old}_vs_{new}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(write(Path(__file__).resolve().parents[1] / "tests" / "panel", sys.argv[1], sys.argv[2]))
