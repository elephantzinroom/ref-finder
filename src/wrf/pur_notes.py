"""The notes under manual pages and patent sheets of the board (R4, split out of pur.py): short, wrapped to the picture's width, at most two lines, centred.

A note is only the readable NAME (a manual's title, a patent's cleaned title). Numbers, applicants, years and links are in the log pages (manuals.html, patents.html) and in the
picture's own name in PureRef (`picture_name`, the full title). Neighbouring notes cannot overlap because no note is wider than its picture (an estimate of the text width:
CHAR_UNITS canvas units per character per unit of text scale; look at a real board in PureRef and change the number if the notes look too wide or too narrow).
"""

from __future__ import annotations

import re
import textwrap

from wrf.models import ImageRecord

NOTE_SCALE = 3.0  # small text (section headings are 8.0)
NOTE_BAND = 130.0  # vertical space for two lines of it
CHAR_UNITS = 9.0  # canvas units one character takes per unit of text scale (estimate)
_PATENT_TITLE = re.compile(r"^(?P<number>[A-Z]{2}\w+): (?P<title>.*?)(?: \((?P<who>[^()]*)\))?$")
_NOISE = re.compile(r"(?i)\b(and|or|&)?\s*(method|process|system|device|apparatus|assembly|arrangement)s?\s+(and|or)?\s*(thereof|therefor|for (the )?(same|use thereof))\b|\bimproved\b|^\s*(an? |the )?(improved )?(apparatus|method|device|system) (and (method|apparatus) )?(for|of|to) ")


def parse_patent(title: str) -> tuple[str, str, str]:
    """(number, title, "applicant, year") of the title the patent sheets carry ("US4539889A: Automatic pistol (Gaston Glock, 1981)")."""
    m = _PATENT_TITLE.match(" ".join((title or "").split()))
    return (m.group("number"), m.group("title"), m.group("who") or "") if m else ("", " ".join((title or "").split()), "")


def clean_patent_title(raw: str) -> str:
    """The patent's title in normal case without the patent-office noise ("AUTOMATIC PISTOL AND METHOD THEREOF" -> "Automatic pistol"; "Apparatus for locking a bolt" -> "Locking a bolt")."""
    text = " ".join(raw.split()).strip(" .;,")
    if text.isupper():
        text = text.lower()
    text = _NOISE.sub(" ", text)
    text = " ".join(text.replace(" ,", ",").split()).strip(" .;,-")
    return text[:1].upper() + text[1:] if text else raw.strip()


def chars_per_line(width_px: float) -> int:
    return max(12, int(width_px / (CHAR_UNITS * NOTE_SCALE)))


def wrap_note(text: str, width_px: float, lines: int = 2) -> str:
    """At most `lines` lines no wider than the picture; a longer text is cut with an ellipsis."""
    wrapped = textwrap.wrap(" ".join(text.split()), width=chars_per_line(width_px)) or [""]
    if len(wrapped) > lines:
        wrapped = wrapped[:lines]
        wrapped[-1] = wrapped[-1][: max(1, len(wrapped[-1]) - 1)].rstrip() + "…"
    return "\n".join(wrapped)


def note_text(rec: ImageRecord, width_px: float = 0.0) -> str:
    """The note of a manual page or a patent sheet: its readable name, wrapped to the picture's width (width 0: one line, cut at 70 characters)."""
    cand = rec.candidate
    if cand.source == "patent":
        title = clean_patent_title(parse_patent(cand.title)[1])
    else:
        title = " ".join((cand.title or cand.domain or "").split())
    return wrap_note(title, width_px) if width_px else title[:70]


def centred_x(x: float, width: float, text: str) -> float:
    """Left edge of the text so that it is centred under a picture at `x` of `width` (the estimate of CHAR_UNITS)."""
    longest = max((len(line) for line in text.split("\n")), default=0)
    return x + max(0.0, (width - longest * CHAR_UNITS * NOTE_SCALE) / 2)


def picture_name(rec: ImageRecord) -> str:
    """The name PureRef shows for the picture: the full title for manual pages and patent sheets (number, title, applicant, year), else the site."""
    cand = rec.candidate
    if cand.source in ("patent", "pdf-diagram") and cand.title:
        return " ".join(cand.title.split())
    return cand.domain or ""


def wants_note(section: str, rec: ImageRecord, noted: set[str]) -> bool:
    """A manual page always has its note; of a patent only the first sheet (the others of the same patent follow it without one)."""
    if section != "patents":
        return True
    key = rec.candidate.page_url or rec.candidate.image_url
    if key in noted:
        return False
    noted.add(key)
    return True
