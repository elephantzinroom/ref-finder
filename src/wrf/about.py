"""The words of the About window (R17), no Qt: name, version, copyright, the web warning, what is checked for safety, the licences folder."""

from __future__ import annotations

import html
import sys
from pathlib import Path

from wrf import version

COPYRIGHT = "© Janko Milic 2026"
WHAT = "Finds weapon reference photos and builds PureRef boards."
TIP = "Tip: the more specific the name, the better the results."
SAFETY = (
    "Pictures are accepted by their content, not their name: only real JPEG, PNG, WebP and GIF files (SVG, HTML, ZIP and EXE are rejected even when named .jpg).",
    "They are opened in a separate worker process with time, size and pixel limits.",
    "The picture libraries are checked with pip-audit before each release. Manual pages on the board are clean pictures made by this app.",
)


NOTICES_NAME = "THIRD_PARTY_NOTICES.txt"


def notices_file() -> Path:
    """The one file with every bundled library's licence (tools/build_licenses.py): next to the installed program; in a source checkout the build folder."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / NOTICES_NAME
    return Path(__file__).resolve().parents[2] / "build" / "licenses" / NOTICES_NAME


def about_html() -> str:
    """Name and version, one line of what it is, the owner, the contact link, and the Safety list. The notices open from a button of the window."""
    from wrf import config

    e = html.escape
    return "".join([
        f"<h2 style='margin:0'>{e(version.NAME)}</h2>",
        f"<p style='margin:2px 0'>Version {e(version.version())}</p>",
        f"<p style='margin:6px 0 2px 0'>{e(WHAT)}</p>",
        f"<p style='margin:2px 0'>{e(COPYRIGHT)} &middot; <a href=\"{e(config.CONTACT_URL)}\">Contact</a></p>",
        "<h3 style='margin:12px 0 2px 0'>Safety</h3>",
        "<ul style='margin:2px 0'>" + "".join(f"<li>{e(line)}</li>" for line in SAFETY) + "</ul>",
    ])
