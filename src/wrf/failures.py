"""failed_downloads.txt: pictures that passed every text / domain filter but could not be downloaded.

Only pictures that were really attempted are listed. Anything the stock, airsoft, game, unlawful-trade or safety filters removed never
reaches the download, so it cannot appear here. Grouped by site, the sites with the most failures first, so a user can open the page and
save a picture by hand. Written as UTF-8 with a BOM so Notepad shows Cyrillic and other scripts correctly.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlparse

from wrf import runfiles
from wrf.models import Candidate

NAME = "failed_downloads.txt"
_SECTION_WORDS = (
    ("disassembled", ("field strip", "disassembl", "taken apart", "exploded", "разборк", "zerleg", "rozebr", "rozbier")),
    ("closeups", ("close up", "close-up", "closeup", "macro", "detail", "marking", "клейм", "nahaufnahme", "detailfoto")),
    ("wear", ("worn", "wear", "rust", "scratch", "patina", "oil", "carbon", "ржав", "потерт", "rost", "verschlissen")),
    ("diagrams", ("manual", "diagram", "drawing", "schematic", "чертеж", "instrukce", "handbuch")),
    ("orthos", ("front view", "rear view", "top view", "вид спереди", "вид сверху")),
    ("side", ("side view", "left side", "right side", "вид сбоку", "profile")),
)


@dataclass
class Failure:
    candidate: Candidate
    reason: str  # plain words for the user
    detail: str = ""  # the technical error, kept in the file for bug reports


def reason(error: str | None) -> str:
    """Plain-words reason for a download error string (FetchResult.error)."""
    e = (error or "").lower()
    if "crawl-delay" in e:
        return "the site asks for a long wait between pictures (only the Deeper search waits that long)"
    if "stopped" in e:
        return "the run was stopped before this picture was fetched"
    if "skipped: did not answer" in e:
        return "the site stopped answering, so nothing more was asked from it in this run"
    if "skipped: long wait" in e and "only the best" in e:
        return "left out: only the best pictures of this site fit the run's time (the Deeper search takes more)"
    if "skipped: long wait" in e:
        return "the site's polite delays would take too long for this run (the Deeper search waits longer)"
    if "file too large" in e:
        return "the picture is too big"
    if "timeout" in e or "timed out" in e:
        return "timed out (the site answered too slowly)"
    if any(k in e for k in ("403", "401", "429", "451", "forbidden", "unauthorized", "too many requests")):
        return "the site blocked the program"
    if "not an image" in e or "text/" in e:
        return "the site sent a web page instead of the picture (it probably blocks programs)"
    if any(k in e for k in ("404", "410", "gone", "not found", "connecterror", "nodename", "name or service", "getaddrinfo")):
        return "dead link (the picture or the site is gone)"
    if "unsupported url scheme" in e:
        return "not a web address the program can download"
    return "could not be downloaded (" + (error or "unknown error")[:80] + ")"


def guess_section(c: Candidate) -> str:
    """Likely board section from the words around the picture (title, query, addresses); 'unknown' when nothing says."""
    text = " ".join([c.title or "", c.query or "", c.page_url or "", c.image_url or ""]).lower()
    for section, words in _SECTION_WORDS:
        if any(w in text for w in words):
            return section
    return "unknown"


def from_results(results) -> list[Failure]:
    """Failures among download results (FetchResult list), in order."""
    return [Failure(r.candidate, reason(r.error), r.error or "") for r in results if not r.ok and not r.small and not r.enough and "stopped" not in (r.error or "").lower() and "wikimedia asked" not in (r.error or "").lower()]  # not "failed": stopped on purpose (by the size peek, by enough pictures, or by the user's Stop)


_ICON = re.compile(r"(?i)\.(?:svg|ico)(?:[?#]|$)|/(?:icons?|sprites?|logos?|share|social)[/_-]|(?:share|social|button|favicon|sprite)[-_.]")


def only_named(failed: list, gun: str, att_board: bool = False) -> list:
    """(0.28.6) The list holds pictures that passed every filter, so a picture whose text does not name the gun (aerial photography, a Facebook post) or an icon / vector / share button does not belong in it."""
    from wrf import rivals

    if gun == "gun":
        return [f for f in failed if not _ICON.search(f.candidate.image_url or "")]
    try:
        keys = rivals.naming_keys(gun) if not att_board else None
    except Exception:
        keys = None
    return [f for f in failed if not _ICON.search(f.candidate.image_url or "") and (keys is None or not keys or rivals.names_ours(rivals.candidate_text(f.candidate), keys))]


def drop_recovered(failed: list[Failure], recovered) -> list[Failure]:
    """Remove the failures whose picture was found anyway (Yandex copy / Web Archive copy): `recovered` are the repaired ImageRecords."""
    got = {r.candidate.original_url for r in recovered if r.candidate.original_url}
    return [f for f in failed if f.candidate.image_url not in got and (f.candidate.original_url or "") not in got]


def render(failed: list[Failure], skipped: dict[str, str] | None = None) -> str:
    head = ["Sites limited or skipped in this run: " + ", ".join(f"{h} ({why})" for h, why in sorted(skipped.items())), ""] if skipped else []
    if not failed:
        return "\n".join(head + ["No pictures failed to download in this run.", ""])
    by_site: dict[str, list[Failure]] = {}
    for f in failed:
        by_site.setdefault(f.candidate.domain or urlparse(f.candidate.image_url).hostname or "unknown site", []).append(f)
    sites = sorted(by_site.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    lines = head + [f"Pictures that could not be downloaded: {len(failed)} from {len(sites)} sites (sites with the most failures first).",
             "These passed every filter but the download failed. Open the page address in your browser to look at the picture or save it by hand.", ""]
    for domain, items in sites:
        lines.append(f"== {domain}  ({len(items)} picture{'s' if len(items) != 1 else ''})")
        for f in items:
            c = f.candidate
            lines += [f"  page:    {c.page_url or '(no page address)'}", f"  picture: {c.image_url}", f"  why:     {f.reason}",
                      f"  likely section: {guess_section(c)}", ""]
    return "\n".join(lines)


def write(failed: list[Failure], out_dir: Path, skipped: dict[str, str] | None = None, stem: str | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (runfiles.name(stem, "failed") if stem else NAME)
    path.write_text(render(failed, skipped), encoding="utf-8-sig", newline="\r\n")
    return path
