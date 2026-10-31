"""The words of the About window (R17), no Qt: name, version, copyright, the web warning, what is checked for safety, the licences folder."""

from __future__ import annotations

import html
import sys
from pathlib import Path

from wrf import version

COPYRIGHT = "Copyright © 2026 Janko Milic. All rights reserved."
UPDATES = "Updates: check your Gumroad library. At start the app can ask one small public file whether a newer version exists (nothing about you is sent; it never downloads or installs anything by itself). Switch it off in Preferences."
WARNING = ("This app searches the public web and sorts pictures automatically. Results can include wrong guns, replicas, game renders or unrelated "
           "pictures, so always check references before you use them. For the best results, search as specifically as you can "
           "(for example \"Mosin-Nagant M91/30\" instead of \"mosin\").")
TIP = "Tip: the more specific the name, the better the results."
LINKS: dict[str, str] = {}  # {"Gumroad": url, "Contact": url, "Terms": url}: filled in at the first release (no address is known yet); shown only when set
SAFETY = (
    "Every picture is checked by its content, not its name: only real JPEG, PNG, WebP and GIF files are accepted (SVG, HTML, ZIP and EXE are rejected even when named .jpg).",
    "Pictures are opened in a separate worker process with time and size limits, and there is a pixel limit against decompression bombs.",
    "The picture libraries (Pillow, OpenCV, pdfium) are updated and checked with pip-audit before each release.",
    "The board's drawing page of a manual is always a clean picture made by this app. PDFs you choose to save come from the sites they were found on.",
)


NOTICES_NAME = "THIRD_PARTY_NOTICES.txt"


def notices_file() -> Path:
    """The one file with every bundled library's licence (tools/build_licenses.py): next to the installed program; in a source checkout the build folder."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / NOTICES_NAME
    return Path(__file__).resolve().parents[2] / "build" / "licenses" / NOTICES_NAME


def about_html() -> str:
    e = html.escape
    links = " &middot; ".join(f'<a href="{e(url)}">{e(name)}</a>' for name, url in LINKS.items())
    parts = [
        f"<h2 style='margin:0'>{e(version.NAME)}</h2>",
        f"<p style='margin:2px 0'>Version {e(version.version())}</p>",
        f"<p style='margin:2px 0'>{e(COPYRIGHT)}</p>",
        f"<p style='margin:2px 0'>{e(UPDATES)}</p>",
    ]
    if links:
        parts.append(f"<p style='margin:2px 0'>{links}</p>")
    parts += [f"<p style='margin:10px 0 2px 0'>{e(WARNING)}</p>", "<h3 style='margin:12px 0 2px 0'>Safety</h3>", "<ul style='margin:2px 0'>" + "".join(f"<li>{e(line)}</li>" for line in SAFETY) + "</ul>",
              "<p style='margin:10px 0 0 0'><a href=\"licenses\">Open-source licences</a></p>"]
    return "".join(parts)
