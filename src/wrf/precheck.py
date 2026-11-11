"""Pre-check for names the gun table does not know (D3): ONE search of the typed name before the run.
(D5: pictures that are not guns but look like an attachment - a sight, a suppressor, a light, a grip - make it an unknown ATTACHMENT, not "no gun found".)

1. Where is it from? The search results' domains (.com.tr, .rs, .cz ...), the script of their titles (Cyrillic, Turkish letters) and maker names in the titles vote
   for a country; only a clear majority counts. The answer is cached per name in the data folder for 30 days.
2. Is it a gun at all? The first pictures of the results (one per site, the first 300 KB, no full downloads) are judged by CLIP: weapon against everything else
   (fruit, food, animals, people, buildings, vehicles, electronics ...). When fewer than 30 % look like weapons the run stops before it starts:
   "No gun called '<name>' found. Check the spelling", with up to 3 close names from the table.
Same search provider and the same text rules as a run; one request per site; nothing here needs a key or an account.
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from urllib.parse import urlparse

import httpx

from wrf import blocklist, config, makers, runctl
from wrf.origin import bundled_table, normalise

CACHE_DAYS = 30
MIN_PICTURES = 5  # fewer readable pictures than this: no verdict (the run goes on as for any unknown name)
GUN_SHARE_MIN = 0.30
SAMPLE = 12
THUMB_BYTES = 300 * 1024
MIN_VOTES = 3
MAJORITY = 0.5
TLD = {"tr": "TR", "rs": "RS", "cz": "CZ", "sk": "SK", "pl": "PL", "ru": "RU", "su": "SU", "ua": "UA", "by": "BY", "de": "DE", "at": "AT", "ch": "CH", "fr": "FR", "it": "IT",
       "es": "ES", "pt": "PT", "se": "SE", "fi": "FI", "no": "NO", "dk": "DK", "hu": "HU", "ro": "RO", "bg": "BG", "hr": "HR", "si": "SI", "gr": "GR", "il": "IL", "jp": "JP",
       "cn": "CN", "kr": "KR", "br": "BR", "in": "IN", "za": "ZA", "ir": "IR", "pk": "PK", "be": "BE", "nl": "NL", "uk": "GB", "ge": "GE", "am": "AM", "az": "AZ", "kz": "KZ"}
# The app's scope is small arms (pistols, rifles, SMGs, shotguns, machine guns, man-portable launchers such as the RPG-7, and their attachments): cannons, artillery
# and guns mounted on vehicles or aircraft are NOT weapons here, they are on the "other" side together with tanks, uniforms and warships (R37).
WEAPON = ("a photo of a firearm", "a machine gun", "a rocket launcher carried by a soldier", "a technical drawing of a gun",
          "a close photo of a rifle held by a person", "a gun magazine or a gun part", "an old pistol or revolver in a museum")
OTHER = ("a piece of fruit or a vegetable", "a pizza or a meal", "an animal", "a portrait of a person", "a landscape or a building", "a car or a vehicle",
         "an electronic device", "a logo or a cartoon", "a household object", "a plant or a flower", "clothing or a bag", "a plug or a cable",
         "a tank", "an armored vehicle", "a military truck", "a warship", "a fighter jet or a helicopter", "artillery or a cannon", "a military uniform",
         "soldiers in uniform marching or posing", "a missile")
# Words after (or before) a gun-like name that say the search is about a vehicle, an aircraft, a missile or kit, not a small arm: "m1 abrams" is not an M1 Garand.
# A name with one of them is pre-checked even when part of it is a gun in the table (a search of its pictures decides, as for any unknown name).
KIT_WORDS = {"abrams", "tank", "tanks", "apc", "ifv", "bmp", "btr", "uniform", "uniforms", "camo", "camouflage", "helmet", "vest", "jet", "fighter", "helicopter", "aircraft",
             "warship", "destroyer", "frigate", "submarine", "truck", "humvee", "jeep", "missile", "rocket", "bomber", "howitzer", "mortar", "leopard", "panzer", "tiger", "sherman",
             "t-72", "t72", "t-90", "t90", "t-34", "t34", "boots", "backpack", "plate", "carrier"}


def kit_words(text: str) -> list[str]:
    """The words of the typed name that point to a vehicle, aircraft, missile or kit (empty for a normal gun name)."""
    return [w for w in normalise(text).split() if w in KIT_WORDS] + [w for w in re.findall(r"[a-z]+-?\d+", text.casefold()) if w in KIT_WORDS]
ATTACHMENT_SHARE_MIN = 0.4  # of the judged pictures: this many look like attachments and the name is an attachment search, not "no gun found"
ATTACHMENT_KINDS = {  # CLIP prompts per attachment type (attachments.QUERY_TERMS keys)
    "optic": ("a rifle scope", "a red dot sight", "a holographic weapon sight", "a night vision monocular", "a reflex sight on a table"),
    "suppressor": ("a gun suppressor", "a silencer for a rifle", "a sound suppressor tube"),
    "muzzle": ("a muzzle brake", "a flash hider", "a compensator for a rifle"),
    "light": ("a weapon flashlight", "a tactical light for a pistol rail"),
    "laser": ("a laser aiming module", "an infrared laser pointer for a rifle"),
    "grip": ("a vertical foregrip for a rifle", "an angled grip"),
    "bipod": ("a rifle bipod", "folding bipod legs"),
    "stock": ("a rifle buttstock", "a folding stock"),
    "mount": ("a picatinny rail handguard", "a scope mount", "a free float rail"),
}
_TURKISH = re.compile(r"[ıİşŞğĞ]")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")


def no_match_text(name: str) -> str:
    """(0.28) Why a name is refused and what to do, in one sentence."""
    return f'No gun or attachment matches "{name}". Check the spelling, or type the maker and the model (for example Glock 19).'


_KEYBOARD_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890")


def is_junk(name: str) -> bool:
    """(0.28) Text that cannot be a gun name, refused before anything is searched: no letter at all (numbers only), a single character, one letter repeated, or a run of keys
    in a row of the keyboard ("asdfgh", "qwerty"). A real short name (MP5, AK, G3, M1, SKS, PKM) always has a letter and a second character that is not a keyboard run."""
    text = normalise(name).replace(" ", "")
    if not text or len(text) < 2 or not any(c.isalpha() for c in text):
        return True
    if len(set(text)) == 1 and len(text) >= 3:
        return True
    return any(len(tok) >= 4 and tok.isalpha() and any(tok in row or tok in row[::-1] for row in _KEYBOARD_ROWS) for tok in normalise(name).split())


class NotAGun(Exception):
    """The name does not look like a gun: the run does not start."""

    def __init__(self, name: str, suggestions: list[str]):
        self.name, self.suggestions = name, suggestions
        super().__init__(no_match_text(name) + (" Did you mean: " + ", ".join(suggestions) + "?" if suggestions else ""))

    def __reduce__(self):  # (sent from the worker process to the window)
        return (self.__class__, (self.name, self.suggestions))


class NoPatents(Exception):
    """"Patents only" and the app has no patents for this gun: nothing is searched, the window says so."""

    def __init__(self, name: str):
        super().__init__(f"No patents for {name}")
        self.name = name


MESSAGE = "This search isn't supported."  # the window and the command line say exactly this: calm, no spelling hint, no suggestions


class BlockedName(NotAGun):
    """The typed name is about homemade / untraceable / illegal-trade weapons or parts (solvent traps, DIY suppressors ...): never searched, nothing is shown."""

    def __init__(self, name: str):
        Exception.__init__(self, MESSAGE)
        self.name, self.suggestions = name, []


@dataclass
class Result:
    verdict: str = "unknown"  # gun | attachment | not_gun | unknown
    country: str | None = None
    share: float | None = None  # share of the judged pictures that look like weapons
    checked: int = 0
    votes: int = 0
    cached: bool = False
    why: str = ""
    kind: str = ""  # the attachment type when verdict is "attachment" (optic, suppressor, light ...)


def suggestions(name: str, limit: int = 3) -> list[str]:
    """Up to 3 close gun names from the table (ASCII labels)."""
    labels: dict[str, str] = {}
    for e in bundled_table().entries:
        for n in e.get("n", [])[:2]:
            if n.isascii() and 3 <= len(n) <= 30:
                labels.setdefault(normalise(n), n)
    close = get_close_matches(normalise(name), list(labels), n=limit, cutoff=0.6)
    return [labels[c] for c in close]


ENGINE_BIAS = {"RU", "SU", "BY", "UA", "KZ"}  # the built-in search is Yandex-heavy: Russian domains and Cyrillic titles say little about where a gun is from


def guess_country(cands, typed_cyrillic: bool = False) -> tuple[str | None, int]:
    """(country, votes) by majority of domain endings, title scripts and maker names; (None, votes) when nothing wins. Votes for the Russian-speaking web
    are ignored unless the name was typed in Cyrillic (the search engine's own bias)."""
    votes: dict[str, int] = {}

    def vote(country: str, weight: int = 1) -> None:
        if country in ENGINE_BIAS and not typed_cyrillic:
            return
        votes[country] = votes.get(country, 0) + weight

    for c in cands:
        host = (urlparse(c.page_url or c.image_url).hostname or "").lower()
        tld = host.rsplit(".", 1)[-1] if "." in host else ""
        if tld in TLD:
            vote(TLD[tld])
        if _TURKISH.search(c.title or ""):
            vote("TR")
        elif _CYRILLIC.search(c.title or ""):
            vote("RU")
        found = makers.find(c.title or "")
        if found:
            vote(found[0].country, 2)
    total = sum(votes.values())
    if total < MIN_VOTES:
        return None, total
    country, n = max(votes.items(), key=lambda kv: kv[1])
    return (country, total) if n / total >= MAJORITY else (None, total)


def _fetch(url: str) -> bytes | None:
    try:
        with httpx.Client(headers={"User-Agent": config.USER_AGENT}, timeout=httpx.Timeout(6.0, connect=4.0), follow_redirects=True) as client:
            with client.stream("GET", url) as r:
                if r.status_code >= 400 or not r.headers.get("content-type", "image").lower().startswith("image"):
                    return None
                body = bytearray()
                for chunk in r.iter_bytes():
                    body.extend(chunk)
                    if len(body) >= THUMB_BYTES:
                        break
                return bytes(body)
    except (httpx.HTTPError, OSError):
        return None


def weapon_probability(paths: list[Path]) -> list[float]:
    """CLIP: the probability that each picture is a weapon (against everything else)."""
    import numpy as np

    from wrf import classify

    rows = []
    for group in (WEAPON, OTHER):
        v = classify._encode_text(group).mean(axis=0)
        rows.append(v / np.linalg.norm(v))
    feats = classify.encode_images(list(paths))
    return [float(x) for x in classify.softmax(classify.text_bank("gun").logit_scale * feats @ np.stack(rows).astype(np.float32).T)[:, 0]]


def attachment_kinds(paths: list[Path]) -> list[str]:
    """CLIP: what each picture is among: an attachment type, a weapon or something else ("weapon" / "other" when it is not an attachment)."""
    import numpy as np

    from wrf import classify

    names = list(ATTACHMENT_KINDS) + ["weapon", "other"]
    groups = [*ATTACHMENT_KINDS.values(), WEAPON, OTHER]
    rows = []
    for g in groups:
        v = classify._encode_text(g).mean(axis=0)
        rows.append(v / np.linalg.norm(v))
    feats = classify.encode_images(list(paths))
    probs = classify.softmax(classify.text_bank("gun").logit_scale * feats @ np.stack(rows).astype(np.float32).T)
    return [names[int(p.argmax())] for p in probs]


def _load_cache(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run(name: str, provider, cache_path: Path | None = None, *, fetch=_fetch, judge=weapon_probability, kinds=None, now: float | None = None) -> Result:
    """The pre-check of `name`. Never raises: any trouble gives verdict "unknown" and the run goes on."""
    cache_path = cache_path or config.DATA_DIR / "precheck.json"
    key = normalise(name)
    now = time.time() if now is None else now
    if kinds is None and judge is weapon_probability:  # the real CLIP judge: also tell attachments from other things (tests pass their own judge and kinds)
        kinds = attachment_kinds
    cache = _load_cache(cache_path)
    hit = cache.get(key)
    if hit and now - hit.get("t", 0) < CACHE_DAYS * 86400:
        return Result(hit["verdict"], hit.get("country"), hit.get("share"), hit.get("checked", 0), hit.get("votes", 0), True, "answered from the cache", hit.get("kind", ""))
    try:
        t0 = time.monotonic()
        found = provider.search(name, limit=30)
        found, _ = blocklist.filter_candidates(found)
        country, votes = guess_country(found, bool(_CYRILLIC.search(name)))
        sample, hosts = [], set()
        for c in found:  # one picture per site: one request per host
            host = urlparse(c.image_url).hostname or ""
            if host and host not in hosts and urlparse(c.image_url).scheme in ("http", "https"):
                hosts.add(host)
                sample.append(c)
            if len(sample) >= SAMPLE:
                break
        with ThreadPoolExecutor(max_workers=8) as pool:
            blobs = list(pool.map(lambda c: fetch(c.image_url), sample))
        paths: list[Path] = []
        with tempfile.TemporaryDirectory() as tmp:
            from PIL import Image, ImageFile

            ImageFile.LOAD_TRUNCATED_IMAGES = True
            for n, blob in enumerate(blobs):
                if not blob:
                    continue
                try:
                    with Image.open(io.BytesIO(blob)) as im:
                        im.convert("RGB").save(Path(tmp) / f"{n}.jpg")
                    paths.append(Path(tmp) / f"{n}.jpg")
                except Exception:
                    continue
            probs = judge(paths) if len(paths) >= MIN_PICTURES else []
            share = (sum(1 for p in probs if p >= 0.5) / len(probs)) if probs else None
            verdict = "unknown" if share is None else ("not_gun" if share < GUN_SHARE_MIN else "gun")
            kind = ""
            if verdict == "not_gun" and kinds is not None:  # not a gun: is it an attachment (a sight, a suppressor, a light ...)?
                labels = kinds(paths)
                found = [k for k in labels if k in ATTACHMENT_KINDS]
                if len(found) / len(labels) >= ATTACHMENT_SHARE_MIN:
                    verdict, kind = "attachment", max(set(found), key=found.count)
        result = Result(verdict, country, share, len(probs), votes, False, f"{len(paths)} pictures read, {votes} votes, {time.monotonic() - t0:.1f} s", kind)
    except Exception as exc:  # a failed pre-check never stops a run
        return Result(why=f"pre-check failed ({type(exc).__name__})")
    if result.verdict != "unknown" or result.country:
        cache[key] = {"t": now, "verdict": result.verdict, "country": result.country, "share": result.share, "checked": result.checked, "votes": result.votes, "kind": result.kind}
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return result
