"""DEVELOPER-ONLY (R29): audit the whole gun table and the attachments table offline (no network): what would a search for each entry do?

    python tools/audit_table.py                 # the report as text: counts and the first examples of every check
    python tools/audit_table.py --csv audit.csv # every flagged entry, one row each
    python tools/audit_table.py --fix           # write the clear fixes into src/wrf/data/origins_extra.json (drop artillery, drop slug names)

Checks, for every entry typed by its own label (the way a user would type it):
  bare       the search name is still the bare typed text and has one word or at most 4 letters and digits ("g3")
  legal      a legal maker name ("GmbH", "Corporation", "Ges.m.b.H.") is part of the search name
  brand      a bracket of the maker field names another gun in the table (the "Franz Pfannl (Erika)" case)
  samename   two different entries resolve to the same search name
  alias      an alias that several entries carry (HK32 also lists "G3")
  catalogue  the search name starts with a catalogue maker (a state plant / concern: 'Kalashnikov pl-15') that the label does not start with
  junk       slug-style names from website addresses ("walther p99 eng", "hk g36 eng"): removed by `drop_name_patterns`
  artillery  cannons, howitzers, anti-aircraft and naval guns, tank guns (not small arms): removed by `drop`
  country    no country
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wrf import attachments, origin, search_name  # noqa: E402
from wrf.origin import normalise  # noqa: E402

EXTRA = ROOT / "src" / "wrf" / "data" / "origins_extra.json"
JUNK = r"(?i)[ _-](eng|rus|ger|fra|pol|cze|ukr)$"  # no backslash: it sits in a JSON file
LEGAL = re.compile(r"(?i)\b(gmbh|ges\.?m\.?b\.?h|corporation|corp\.?|inc\.?|ltd\.?|llc|s\.?p\.?a\.?|s\.?a\.?|ag|company)\b")
ARTILLERY = re.compile(r"(?i)(\bcannon\b|howitzer|autocannon|\bkanone|\bkanon\b|geschütz|artillery|\bsig 33\b|flak|\bpak\b|field gun|naval gun|anti-aircraft|\baa gun|tank gun|\bkwk\b|"
                       r"railway|\bsk [lc]/|\bcm [a-z]|\bcm/|mountain gun|infantry gun|infanteriegeschütz|\bcannone\b|\bk \(e\)|siege gun|divisional gun|regimental gun|\bmortar\b|"
                       r"\bgun mount|\bpaw 600\b|trench gun|aaa guns|\buto c|anti-tank gun|maxim-nordenfelt|\btaK\b|tornautomatpjäs|\bkanon pl\b|feldkanone|feldgeschütz|gebirgs)")
KEEP_AS_SMALL_ARMS = {"Q"}  # (placeholder: entries listed here by id stay even when a name looks like artillery)


def search_name_of(label: str) -> tuple[str, "origin.Origin"]:
    where = origin.lookup(label)
    return search_name.for_origin(where.corrected or label, where), where


def audit() -> dict[str, list[tuple]]:
    table = origin.bundled_table()
    out: dict[str, list[tuple]] = defaultdict(list)
    seen: dict[str, list[str]] = defaultdict(list)
    alias_owners: dict[str, set[int]] = defaultdict(set)
    labels = {normalise(e["n"][0]): i for i, e in enumerate(table.entries) if e.get("n")}
    for i, e in enumerate(table.entries):
        names = e.get("n") or []
        if not names:
            continue
        label, q = names[0], e.get("q", "")
        if not (e.get("c") or e.get("mc")):
            out["country"].append((q, label))
        if ARTILLERY.search(label) and "submachine" not in label.lower():
            out["artillery"].append((q, label))
        if any(re.search(JUNK, n) for n in names):
            out["junk"].append((q, label, [n for n in names if re.search(JUNK, n)][:2]))
        for n in names[1:12]:
            key = normalise(n)
            if key and key != normalise(label):
                alias_owners[key].add(i)
        for bracket in re.findall(r"\(([^)]*)\)", e.get("m") or ""):
            j = labels.get(normalise(bracket))
            if j is not None and j != i:
                out["brand"].append((q, label, e.get("m"), table.entries[j]["n"][0]))
        name, where = search_name_of(label)
        if LEGAL.search(name):
            out["legal"].append((q, label, name))
        tokens = normalise(name).split()
        if tokens and tokens[0] in search_name.CATALOGUE_MAKERS and normalise(label).split()[:1] != tokens[:1]:
            out["catalogue"].append((q, label, name))
        if len(tokens) <= 1 or len("".join(tokens)) <= 4:
            out["bare"].append((q, label, name))
        seen[normalise(name)].append(f"{q} {label}")
    for name, owners in seen.items():
        if len(owners) > 1:
            out["samename"].append((name, owners[:4]))
    for key, idx in alias_owners.items():
        if len(idx) > 1 and len(key) >= 2:
            out["alias"].append((key, [table.entries[i]["n"][0] for i in sorted(idx)][:5]))
    return out


def audit_attachments() -> list[tuple]:
    rows = []
    for e in attachments.table().entries:
        label = e["n"][0]
        where = origin.lookup(label)
        name = search_name.for_origin(label, where)
        if len(normalise(name).split()) <= 1:
            rows.append((e.get("q", ""), label, name))
    return rows


def fix() -> int:
    """Clear fixes into origins_extra.json: artillery entries dropped, slug names removed (everything else is for a human)."""
    d = json.loads(EXTRA.read_text(encoding="utf-8"))
    drop = set(d.get("drop", []))
    ids = {q for q, *_ in audit()["artillery"] if q and q not in KEEP_AS_SMALL_ARMS}
    d["drop"] = sorted(drop | ids)
    d["drop_name_patterns"] = [JUNK]
    with open(EXTRA, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, indent=1, ensure_ascii=False))
    print(f"dropped {len(ids)} artillery entries; slug names removed by the pattern {JUNK!r}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv")
    ap.add_argument("--fix", action="store_true")
    args = ap.parse_args(argv)
    if args.fix:
        return fix()
    res = audit()
    res["attachments-bare"] = audit_attachments()
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            for check, rows in res.items():
                for r in rows:
                    w.writerow([check, *[json.dumps(x, ensure_ascii=False) if isinstance(x, list) else x for x in r]])
    for check, rows in res.items():
        print(f"== {check}: {len(rows)}")
        for r in rows[:8]:
            print("   ", *r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
