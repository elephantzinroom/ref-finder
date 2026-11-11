"""The title-stage name gate (0.28, items 8, 15d, 18d, 19b): a result whose title / address cannot be about the typed gun is dropped BEFORE it is downloaded and CLIP-checked.

Three cases, each with its own rule (everything else passes untouched, as before):
  * an UNKNOWN name (not in the app's tables, e.g. "Vortex Zzz-9"): every word of the typed name must be in the title or address (zzz9 / zzz-9 count as one word);
  * an ORDINARY-WORD model name (Kolibri, Bravo, Python, Cobra, Viper ... in any language): the text must also have the maker, a word of the entry's own names (a caliber, "Pfannl") or a
    gun word, and no obvious other-thing noun (hummingbird, typewriter, carpet, earrings ...) may stand without a gun word;
  * a SHORT model number ("TOZ-34", "CZ 75"): the text must name the gun (any of its names, in any script) or have the maker or a gun word, so "Galaxy A34" and "BMW E34" never get to download.
The same rule vets an archive.org document's title (archive_docs.py). Pure: no network."""

from __future__ import annotations

import re

from wrf import origin

GUN_WORDS = re.compile(
    r"(?<![^\W_])(?:pistols?|pistole|pistola|pistolet|rifles?|revolvers?|carbines?|shotguns?|firearms?|handguns?|machine\s?guns?|submachine|smg|sidearm|guns?|gewehr|flinte|büchse|fusil|fucile|"
    r"fusile|escopeta|rifle|karabin|pistolety|пистолет\w*|винтовк\w*|ружь\w*|ружьё|ружье|револьвер\w*|автомат\w*|карабин\w*|оружи\w*|пулемёт\w*|пулемет\w*|"
    r"拳銃|手枪|步枪|小銃|ピストル|라이플|권총)(?![^\W_])", re.IGNORECASE)
COMMON = frozenset("""kolibri colibri kolibry hummingbird bravo romeo python cobra viper scorpion hornet eagle falcon hawk wolf bear tiger panther lynx cougar puma jaguar mamba anaconda raptor
ranger patriot defender sentinel guardian shadow ghost phantom spirit thunder lightning storm hurricane tornado apache comanche mustang bulldog rhino wasp spider bobcat badger fox owl
sparrow swift starling raven crow dragon lion leopard cheetah wildcat coyote ocelot stinger sting arrow dart lancer spear sabre saber rapier dagger hammer anvil
колибри кобра гюрза удав стриж ирбис рысь тигр вихрь буря гроза гром""".split())
OTHER_THINGS = re.compile(
    r"(?<![^\W_])(?:birds?|hummingbirds?|typewriters?|carpets?|rugs?|earrings?|necklaces?|pendants?|boats?|yachts?|coins?|markers?|dental|tips|polycarbonate|tattoo|mattress|hotel|restaurant|"
    r"птиц\w*|пишущ\w*|ковёр|ковер|серьги|лодк\w*)(?![^\W_])", re.IGNORECASE)
_SPLIT = re.compile(r"[\s\-–—_/.,:;()\[\]\"'«»]+")


def squash(text: str) -> str:
    """Letters and digits only, lower case: "Zzz-9" -> "zzz9"."""
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def tokens(text: str) -> list[str]:
    return [t for t in _SPLIT.split((text or "").casefold()) if t]


def _word_set(text: str) -> set[str]:
    toks = tokens(text)
    return set(toks) | {a + b for a, b in zip(toks, toks[1:])}  # (also two words glued: "zzz" + "9" = "zzz9")


class Gate:
    """What a result's text must hold for the typed gun. `mode` is "unknown", "common" or "short"; `None` from `for_gun` means no gate."""

    def __init__(self, mode: str, words: list[str], companions: set[str], keys=None, digits: list[str] | None = None) -> None:
        self.mode, self.words, self.companions, self.keys, self.digits = mode, words, companions, keys, digits or []

    def passes(self, text: str) -> bool:
        have = _word_set(text)
        flat = squash(text)
        if self.mode == "unknown":
            return all(w in have or (len(w) >= 6 and w in flat) for w in self.words)  # (a long word may sit inside a domain: vortexoptics.com)
        has_gun_word = bool(GUN_WORDS.search(text))
        if self.mode == "common":
            if OTHER_THINGS.search(text) and not has_gun_word:
                return False
            return has_gun_word or any(c in have or (len(c) > 4 and c in flat) for c in self.companions)
        # short model number: only a text that holds the number ("34", "a34") but not the gun is a clash; a text without the number is not this rule's business
        from wrf import rivals

        if not any(d in flat for d in self.digits):
            return True
        return has_gun_word or any(c in have for c in self.companions) or bool(self.keys and rivals.names_ours(text, set(self.keys)))


def for_gun(gun: str, where, name_known: bool, keys=None) -> Gate | None:
    """The gate for this run's gun, or None (nothing is checked beyond the usual filters)."""
    gun = (gun or "").strip()
    if not gun or gun == "gun" or (name_known and getattr(where, "attachment", None)):  # (a known attachment has its own rule: attachments.name_rule)
        return None
    words = [squash(t) for t in tokens(gun) if squash(t)]
    if not words:
        return None
    if not name_known:
        return Gate("unknown", [squash(w) for w in gun.split() if squash(w)], set())  # "Zzz-9" is ONE word: zzz9
    entry = getattr(where, "attachment", None) or origin.bundled_table().find(gun) or {}
    maker = {squash(t) for t in tokens(str(entry.get("m") or getattr(where, "manufacturer", "") or "")) if len(squash(t)) > 2}
    own_tokens = {squash(t) for name in (entry.get("n") or []) for t in tokens(name) if t.isascii()} - COMMON
    if any(w in COMMON for w in words):
        if maker & set(words):  # the typed name already holds the maker ("Colt Python"): its queries are specific enough, no gate
            return None
        calibers = {c for name in (entry.get("n") or []) for c in _word_set(name) if re.fullmatch(r"\d+(?:mm|мм)", c)}  # "2 mm" / "2mm" / "2.7 mm" -> 2mm, 7mm
        return Gate("common", words, maker | calibers | {w for w in own_tokens if len(w) > 3 and w not in COMMON and w.isalpha()})
    short_digits = [w for w in words if w.isdigit() and len(w) <= 3] or [re.sub(r"\D", "", w) for w in words if re.search(r"[a-z]\d{1,3}$", w) and len(re.sub(r"\D", "", w)) <= 3]
    alpha = [w for w in words if w.isalpha()]
    if short_digits and alpha and keys:
        return Gate("short", words, maker, keys, [d for d in short_digits if d])
    return None


def apply(per_query: list[list], gate: Gate | None, on_drop=None) -> tuple[list[list], int]:
    """(the lists without the results that fail the gate, how many were dropped). Text = title + page and image address words + the domain."""
    if gate is None:
        return per_query, 0
    from wrf import rivals

    out, dropped = [], 0
    for lst in per_query:
        kept = []
        for c in lst:
            text = rivals.candidate_text(c) + " " + (c.domain or "")
            if gate.passes(text):
                kept.append(c)
            else:
                dropped += 1
                if on_drop is not None:
                    on_drop(c, gate.mode)
        out.append(kept)
    return out, dropped


def title_passes(gate: Gate | None, title: str) -> bool:
    """For a document (archive.org item): the gate applied to its title / identifier text."""
    return True if gate is None else gate.passes(title)
