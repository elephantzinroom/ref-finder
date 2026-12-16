"""(2026-12-16) The app's license, GPL-3.0 (shown by the installer, opened from About) and the notices script's package folders."""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

from wrf import about

ROOT = Path(__file__).resolve().parents[1]


def test_the_license_file_exists_and_says_the_main_points():
    text = about.license_file().read_text(encoding="utf-8")
    for words in ("GNU General Public License", "version 3", "COPYING.txt", "github.com/elephantzinroom/ref-finder",
                  "belongs to its photographer", "THIRD_PARTY_NOTICES.txt", "replace the Qt libraries"):
        assert words in text, words
    assert "single-user" not in text.casefold() and "one copy per artist" not in text
    # (2026-12-16) the repository's LICENSE is the full GPL-3.0 text, the same file the installer copies as COPYING.txt
    gpl = (ROOT / "packaging" / "licenses" / "GPL-3.0.txt").read_bytes()
    assert (ROOT / "LICENSE").read_bytes() == gpl and b"Version 3, 29 June 2007" in gpl
    # LGPL: no blanket ban on reverse engineering
    assert "reverse" not in text.casefold()


def test_the_installer_shows_and_installs_the_license():
    iss = (ROOT / "packaging" / "wrf.iss").read_text(encoding="utf-8")
    assert "LicenseFile=LICENSE.txt" in iss and 'Source: "LICENSE.txt"; DestDir: "{app}"' in iss
    assert 'Source: "licenses\\GPL-3.0.txt"; DestDir: "{app}"; DestName: "COPYING.txt"' in iss


def test_a_package_without_top_level_txt_is_found_by_its_folders():
    sys.path.insert(0, str(ROOT / "tools"))
    import build_licenses

    class Dist:
        metadata = {"Name": "protobuf"}
        files = [PurePosixPath("google/protobuf/__init__.py"), PurePosixPath("protobuf-6.0.dist-info/RECORD")]

        def read_text(self, name):
            return None

    assert "google" in build_licenses._top_names(Dist())
