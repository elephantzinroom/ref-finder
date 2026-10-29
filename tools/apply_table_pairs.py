"""DEVELOPER-ONLY, run once (2026-10-29, R29 follow-up): the 23 pairs of table entries that resolve to the same search name, checked one by one.

    python tools/apply_table_pairs.py          # writes src/wrf/data/origins_extra.json (idempotent: running it again changes nothing)

MERGED (the same gun twice): the better documented entry stays, the other one's names are added to it and its Wikidata id is kept as `q_alias`.
CLASH (two different guns with one name): both stay, with distinct labels, one `family` and a `pick` text, so the "Did you mean?" picker asks.
DROPPED: crew-served guns (railway gun, anti-tank guns, recoilless guns) that are not small arms (R37).
SPLIT: "FN Browning 150" (the Belgian .22 sporting pistol) is its own entry; its names are removed from the Browning Buck Mark.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "src" / "wrf" / "data" / "origins.json"
EXTRA = ROOT / "src" / "wrf" / "data" / "origins_extra.json"

# keep, [merged-away]
MERGES = [
    ("Q142928", ["Q110271008"]),  # OTs-14 Groza
    ("Q4056281", ["Q137771595"]),  # Korovin assault rifle (two Wikidata items, the same labels)
    ("Q24894226", ["Q112933136"]),  # SIG MCX
    ("MF:alfa-44-alfa-55-2", ["MF:alfa-44-alfa-55-3"]),
    ("MF:lwrc-six8-uciw", ["MF:lwrc-six8-uciw-3"]),
    ("Q4127959", ["Q3143458"]),  # Husqvarna M/40 pistol (country: Sweden)
    ("X017", ["MF:milkor-mgl-eng"]),  # Milkor MGL
    ("X067", ["Q4549288"]),  # S&T Motiv K14
    ("X014", ["Q6068772"]),  # Remington R11 RSASS
    ("X070", ["Q56807989"]),  # Glock 19X
    # 0.20.6: the maker + model search names made three more pairs visible
    ("Q1192651", ["MF:st-kinetics-sar-21-eng"]),  # SAR 21
    ("Q4052591", ["Q85847022"]),  # Valmet Rk 71
    ("Q111710863", ["MF:ngsw-r-sig-mcx-spear-2"]),  # SIG Sauer M7 = the SIG NGSW-R
]
DROPS = ["Q544999", "Q48948511",  # TM-1-180 railway gun
         "Q65066760", "Q109017815",  # 25 mm APX modele 1937 anti-tank gun
         "Q6713888", "Q1323988",
         "MF:ngsw-r-textron-2"]  # (0.20.6) the Textron NGSW-R prototype: not the M7, and its name made it resolve to the M7  # M60 82 mm and M40 106 mm recoilless guns (the M60 machine gun and the M40 rifle stay)
# clash: Q -> (new label, family, pick text, run_as)
CLASHES = {
    "Q148247": ("Zastava M70 rifle", "m70", "the Zastava M70 assault rifle (AK type)", "Zastava M70 rifle"),
    "Q15134664": ("Zastava M70 pistol", "m70", "the Zastava M70 pistol", "Zastava M70 pistol"),
    "Q4053549": ("Zastava M84 Škorpion", "zastava-m84", "the M84 Škorpion machine pistol", "Zastava M84 Skorpion"),
    "Q11306930": ("Zastava M84 machine gun", "zastava-m84", "the M84 general-purpose machine gun", "Zastava M84 machine gun"),
    "Q1142312": ("Type 56 assault rifle", "type-56", "the Chinese Type 56 assault rifle (AK type)", "Type 56 assault rifle"),
    "Q10846132": ("Type 56 carbine", "type-56", "the Chinese Type 56 semi-automatic carbine (SKS type)", "Type 56 carbine"),
    "Q968780": ("Vepr (Ukrainian rifle)", "vepr", "the Ukrainian Vepr rifle", "Vepr Ukrainian rifle"),
    "Q4107336": ("Molot Vepr rifle", "vepr", "the Russian Molot Vepr rifle (AK type)", "Molot Vepr rifle"),
    "Q1009592": ("Gepard anti-materiel rifle", "gepard", "the Hungarian Gepard anti-materiel rifle", "Gepard anti-materiel rifle"),
    "Q15966701": ("Gepard submachine gun", "gepard", "the Russian Gepard submachine gun", "Gepard submachine gun"),
    "Q276568": ("Type 80 machine pistol", "type-80", "the Chinese Type 80 machine pistol", "Type 80 pistol"),
    "Q1059689": ("Type 80 machine gun", "type-80", "the Chinese Type 80 general-purpose machine gun", "Type 80 GPMG"),
    "Q597743": ("Type 92 heavy machine gun", "type-92", "the Japanese Type 92 heavy machine gun", "Type 92 heavy machine gun"),
    "Q1441148": ("Type 92 aircraft machine gun", "type-92", "the Japanese Type 92 aircraft machine gun", "Type 92 aircraft machine gun"),
    "Q4363685": ("Kalashnikov submachine gun (1942)", "kalashnikov-smg", "Kalashnikov's 1942 submachine gun", "Kalashnikov submachine gun 1942"),
    "Q137794368": ("Kalashnikov submachine gun (1948)", "kalashnikov-smg", "Kalashnikov's 1948 submachine guns", "Kalashnikov submachine gun 1948"),
    "Q11818668": ("Lucznik PMM submachine gun", "pmm", "the Polish PMM submachine gun", "Lucznik PMM"),
    "Q12667378": ("Makarov PMM pistol", "pmm", "the Russian PMM (modernised Makarov) pistol", "Makarov PMM"),
    "Q5015029": ("CZ 75 Tactical Sports", "", "", ""),  # a variant of the CZ 75, not the CZ 75 itself: its own label; the bare "CZ 75" stays with the original
}
REMOVE = {
    "Q15134664": ["Zastava M70 M70A M70B M70A1 M70AB1 M70AB2 M70B1 M05E assault rifle (Serbia / former Yugoslavia)"],  # the rifle's name, wrongly on the pistol
    "Q5015029": ["CZ 75"],
    "Q1389335": ["FN Browning Kleinkaliber Selbstladepistole", "FN Browning 150", "FN 150"],  # now their own entry X101
}
FN150 = {"q": "X101", "n": ["FN Browning 150", "FN 150", "FN Browning Kleinkaliber Selbstladepistole"], "c": ["BE"], "mc": ["BE"], "m": "FN Herstal",
         "v": "split from Wikidata's Browning Buck Mark (R29 follow-up): the Belgian .22 sporting pistol, not the later American Buck Mark", "common": False}


def main() -> int:
    base = {e["q"]: e for e in json.loads(BASE.read_text(encoding="utf-8"))["entries"]}
    d = json.loads(EXTRA.read_text(encoding="utf-8"))
    hand = {e["q"]: e for e in d["entries"]}
    years = json.loads((ROOT / "src" / "wrf" / "data" / "years.json").read_text(encoding="utf-8")).get("years", {})
    patch = d.setdefault("patch", {})
    drop = set(d.get("drop", []))

    def entry(q: str) -> dict:
        return hand.get(q) or base[q]

    for keep, gone in MERGES:
        target = hand.get(keep)
        for g in gone:
            src = entry(g)
            if target is not None:  # a hand entry stays: the other one's names, labels, year and Wikidata id go into it
                target["n"] = list(dict.fromkeys(target["n"] + src.get("n", [])))
                for key in ("y", "l"):
                    if src.get(key) and not target.get(key):
                        target[key] = src[key]
                if not target.get("y") and years.get(g):  # the year of the dropped Wikidata item (data/years.json)
                    target["y"] = years[g]
                target["q_alias"] = sorted(set(target.get("q_alias", [])) | {g})
            else:
                p = patch.setdefault(keep, {})
                p["names"] = list(dict.fromkeys(p.get("names", []) + [n for n in src.get("n", []) if n not in entry(keep)["n"]]))
                p["q_alias"] = sorted(set(p.get("q_alias", [])) | {g})
            if g in base:
                drop.add(g)
            else:
                d["entries"] = [e for e in d["entries"] if e["q"] != g]
    junk = re.compile(r"(?i)[ _-](eng|rus|ger|fra|pol|cze|ukr)$")  # slug-style names of the merged-in entries
    for e in d["entries"]:
        e["n"] = e["n"][:1] + [n for n in e["n"][1:] if not junk.search(n)]
    for g in DROPS:
        drop.add(g)
    patch["Q4127959"] = {**patch.get("Q4127959", {}), "c": ["SE"], "mc": ["SE"]}
    for q, (label, family, pick, run_as) in CLASHES.items():
        p = patch.setdefault(q, {})
        p["label"] = label
        if family:
            p.update(family=family, pick=pick, run_as=run_as)
    for q in ("Q148247", "Q15134664"):  # the labels now end in "rifle" / "pistol": the bare "M70" must still find both (the picker for "M70": Winchester, Zastava rifle, Zastava pistol)
        patch[q]["names"] = list(dict.fromkeys(["M70"] + patch[q].get("names", [])))
    for q, names in REMOVE.items():
        patch.setdefault(q, {})["remove_names"] = names
    if "X101" not in {e["q"] for e in d["entries"]}:
        d["entries"].append(FN150)
    d["drop"] = sorted(drop)
    with open(EXTRA, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(d, indent=1, ensure_ascii=False))
    print(f"merged {sum(len(g) for _, g in MERGES)} entries, relabelled {len(CLASHES)}, dropped {len(DROPS)}, names removed from {len(REMOVE)} entries, new entry X101")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
