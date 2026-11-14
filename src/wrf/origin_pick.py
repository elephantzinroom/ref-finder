"""The "Did you mean?" picker: when a typed name is really several different guns, offer 2-4 choices before the run.

A name is ambiguous when
  * entries of one FAMILY (origins_extra.json "family": the three AR-15s) all carry the typed name, or
  * two or more different guns (a different country or a different kind of gun) tie on the best match of the name: the same rank, the same exactness
    (M1 = Garand / carbine / Benelli M1; MP-18 = Bergmann / Baikal; PMM = Polish / Russian; M70 = Zastava / Winchester).
It is never offered when one match clearly wins (an exact label beats aliases; "AK-74" is the AK-74 family of one country and kind).
Each choice has a name, the kind of gun, the country, and the text the run then searches for.
"""

from __future__ import annotations

from wrf import config

from dataclasses import dataclass

from wrf import origin, rivals

SAME_COUNTRY = {"YU": "RS", "SU": "RU", "CS": "CZ", "DD": "DE"}  # one lineage: Zastava M70 (RS / YU) is not two guns
KINDS = {"pistol": "pistol", "rifle": "rifle", "smg": "submachine gun", "shotgun": "shotgun"}
MAX_CHOICES = config.ORIGIN_PICK_MAX_CHOICES


@dataclass(frozen=True)
class Choice:
    label: str  # the gun's name
    kind: str  # pistol | rifle | submachine gun | shotgun | firearm
    country: str
    run_as: str  # what the run searches for when this is picked
    note: str = ""  # "modern civilian AR-15 (default)"
    q: str = ""

    def text(self) -> str:
        bits = [self.label, self.kind, self.country]
        return " - ".join(b for b in bits if b) + (f"  ({self.note})" if self.note else "")


def _kind(entry: dict) -> str:
    return KINDS.get(rivals.gun_type(entry["n"][0]) or "", "firearm")


def _choice(entry: dict) -> Choice:
    label = entry["n"][0]
    return Choice(label, _kind(entry), (entry.get("c") or entry.get("mc") or [""])[0], entry.get("run_as") or label, entry.get("pick", ""), entry.get("q", ""))


def _documented(entry: dict) -> int:
    return len(entry.get("n", [])) + len(entry.get("l", {}))


def choices(query: str, table: origin.Table | None = None, limit: int = MAX_CHOICES) -> list[Choice]:
    """The picker's choices for `query`; empty when one gun clearly wins (the usual case)."""
    table = table or origin.bundled_table()
    tokens = origin.normalise(query).split()
    hits = table.hits(tokens) if tokens else []
    # only when the WHOLE typed name is the ambiguous one ("AR-15 rifle" / "AR-15 oil" are specific enough)
    hits = [h for h in hits if h[2] == " ".join(tokens)]
    if not hits:
        return []
    by_entry: dict[int, tuple[int, str]] = {}
    for i, rank, key in hits:
        if i not in by_entry or rank < by_entry[i][0]:
            by_entry[i] = (rank, key)
    entries = {i: table.entries[i] for i in by_entry}
    count: dict[str, int] = {}
    for e in entries.values():
        if e.get("family"):
            count[e["family"]] = count.get(e["family"], 0) + 1
    families = [f for f, n in count.items() if n >= 2]  # two or more members of one family carry the typed name
    if families:  # all members of the family, the default first
        fam = sorted(families)[0]
        # (only the members that carry the typed name: "Zastava M70" does not offer the Winchester)
        members = [e for e in table.entries if e.get("family") == fam and any(table.entries[i] is e for i in by_entry)]
        members.sort(key=lambda e: (0 if "default" in e.get("pick", "") else 1, -_documented(e)))
        return [_choice(e) for e in members][:limit]

    levels = {i: table._quality(e, by_entry[i][0], by_entry[i][1])[:2] for i, e in entries.items()}
    best = max(levels.values(), key=lambda q: (q[0] == 2, q[0] == 1, q[1]))
    # a label that IS the typed name, or the only label made of maker + typed name (HK G36 for "G36"), clearly wins; equal exact labels tie
    # (PMM, Vepr)
    top = [i for i, q in levels.items() if q[0] == best[0] and q[1] == best[1]]
    tied = [entries[i] for i in top] if best[0] == 2 else ([entries[top[0]]] if len(top) == 1 and best[0] == 1 else [entries[i] for i in top])
    unique: dict[tuple[str, str], dict] = {}
    for e in sorted(tied, key=lambda e: -_documented(e)):
        c = _choice(e)
        unique.setdefault((origin.normalise(c.label), SAME_COUNTRY.get(c.country, c.country)), e)
    picks = [_choice(e) for e in unique.values()]
    if len(picks) < 2 or len({(SAME_COUNTRY.get(c.country, c.country), c.kind) for c in picks}) < 2:
        return []  # one gun, or the same kind of gun from the same country: nothing to ask
    return picks[:limit]
