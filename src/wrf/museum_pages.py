"""Item pages of museum aggregators (batch 4 picks): the full-size picture and the item's OWN licence.

Europeana (checked on two item pages, 2026-10-24): the rights statement of the item is a link to creativecommons.org / rightsstatements.org (first in
the page, repeated in the `edmRights` field), and the full-size picture is the "Download JPEG" link on proxy.europeana.eu/media/. The licence goes to
`Candidate.licence` and from there into the `license` column of sources.csv (museums.attribution), so every Europeana picture says whether it is
Public Domain, CC0, CC BY ... or In Copyright.
"""

from __future__ import annotations

import html as htmllib
import re
from urllib.parse import urlparse

_RIGHTS = re.compile(r"https?://(?:creativecommons\.org|rightsstatements\.org)/[A-Za-z0-9/._-]+", re.IGNORECASE)
_MEDIA = re.compile(r"https?://proxy\.europeana\.eu/media/[^\"'<>\s]+", re.IGNORECASE)
_CC = re.compile(r"creativecommons\.org/licenses/([a-z-]+)/(\d\.\d)", re.IGNORECASE)
_STATEMENTS = {
    "inc": "In Copyright (no open licence)", "inc-edu": "In Copyright, educational use only", "inc-ruu": "In Copyright, rights-holder unlocatable",
    "inc-ow-eu": "In Copyright, orphan work", "noc-nc": "No Copyright, non-commercial use only", "noc-oklr": "No Copyright, other legal restrictions",
    "noc-cr": "No Copyright, contractual restrictions", "noc-us": "No Copyright in the United States", "cne": "Copyright not evaluated", "und": "Copyright undetermined",
    "nkc": "No known copyright",
}


def licence_text(url: str) -> str:
    """A readable licence for a creativecommons.org / rightsstatements.org address ("" when it is neither)."""
    u = url.lower().rstrip("/")
    if "publicdomain/mark" in u:
        return "Public Domain Mark 1.0"
    if "publicdomain/zero" in u:
        return "CC0 1.0"
    m = _CC.search(u)
    if m:
        return f"CC {m.group(1).upper()} {m.group(2)}"
    if "rightsstatements.org/vocab/" in u:
        code = u.split("/vocab/", 1)[1].split("/", 1)[0]
        return _STATEMENTS.get(code, f"rights statement {code.upper()}")
    return ""


def europeana(html: str) -> tuple[list[str], str]:
    """(full-size picture addresses, the item's licence) of a Europeana item page; ([], "") for anything else."""
    text = htmllib.unescape(html or "")
    rights = _RIGHTS.search(text)
    media = list(dict.fromkeys(m.group(0) for m in _MEDIA.finditer(text)))[:3]
    return media, licence_text(rights.group(0)) if rights else ""


def read(page_url: str, html: str) -> tuple[list[str], str]:
    """The extra pictures and the licence a museum page gives (only Europeana item pages: /item/ on europeana.eu)."""
    u = urlparse(page_url)
    if (u.hostname or "").endswith("europeana.eu") and "/item/" in u.path:
        return europeana(html)
    return [], ""
