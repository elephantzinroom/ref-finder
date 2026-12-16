"""The words of the About window (R17), no Qt: name, version, copyright, the web warning, what is checked for safety, the licences folder."""

from __future__ import annotations

import html
import sys
from pathlib import Path

from wrf import version

COPYRIGHT = "© 2026 Janko Milic"
TIP = "Tip: the more specific the name, the better the results."


NOTICES_NAME = "THIRD_PARTY_NOTICES.txt"


def notices_file() -> Path:
    """The one file with every bundled library's licence (tools/build_licenses.py): next to the installed program; in a source checkout the build folder."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / NOTICES_NAME
    return Path(__file__).resolve().parents[2] / "build" / "licenses" / NOTICES_NAME


LICENSE_NAME = "LICENSE.txt"


def license_file() -> Path:
    """(2026-12-16) the app's license notice (GPL-3.0, and a note on the pictures): next to the installed program (the installer puts it there); in a source checkout
    packaging/LICENSE.txt."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / LICENSE_NAME
    return Path(__file__).resolve().parents[2] / "packaging" / LICENSE_NAME


def about_html() -> str:
    """Right of the logo, only: the name (bold), the version, the owner, the contact e-mail, the GitHub Issues link and the source code link. The notices open from a button of the window."""
    from wrf import config

    e = html.escape
    mail = getattr(config, "CONTACT_EMAIL", "")
    return "".join([
        f"<p style='margin:0'><b style='font-size:14pt'>{e(version.NAME)}</b></p>",
        f"<p style='margin:4px 0 0 0'>Version {e(version.version())}</p>",
        f"<p style='margin:2px 0'>{e(COPYRIGHT)}</p>",
        f"<p style='margin:6px 0 0 0'><a href=\"mailto:{e(mail)}\">{e(mail)}</a></p>" if mail else "",
        f"<p style='margin:2px 0'><a href=\"{e(config.ISSUES_URL)}\">Questions and problems</a> (GitHub)</p>",
        f"<p style='margin:2px 0'><a href=\"{e(config.SOURCE_URL)}\">Source code</a> (GPL-3.0)</p>",
    ])
