"""(2026-11-15) The app's own single-user license (shown by the installer, opened from About) and the notices script's package folders."""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

from wrf import about

ROOT = Path(__file__).resolve().parents[1]


def test_the_license_file_exists_and_says_the_main_points():
    text = about.license_file().read_text(encoding="utf-8")
    for words in ("SINGLE-USER LICENSE", "commercial", "one copy per artist", "belongs to its photographer", '"as is"', "THIRD_PARTY_NOTICES.txt",
                  "replace the Qt libraries"):
        assert words in text, words
    # LGPL: no blanket ban on reverse engineering
    assert "reverse" not in text.casefold()


def test_the_installer_shows_and_installs_the_license():
    iss = (ROOT / "packaging" / "wrf.iss").read_text(encoding="utf-8")
    assert "LicenseFile=LICENSE.txt" in iss and 'Source: "LICENSE.txt"; DestDir: "{app}"' in iss


def test_a_package_without_top_level_txt_is_found_by_its_folders():
    sys.path.insert(0, str(ROOT / "tools"))
    import build_licenses

    class Dist:
        metadata = {"Name": "protobuf"}
        files = [PurePosixPath("google/protobuf/__init__.py"), PurePosixPath("protobuf-6.0.dist-info/RECORD")]

        def read_text(self, name):
            return None

    assert "google" in build_licenses._top_names(Dist())
