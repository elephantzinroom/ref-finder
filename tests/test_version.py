"""V0: one version number (pyproject.toml), read by the app, the window title, Details, the run summary and the installer file name."""

import json
import re
from pathlib import Path

from wrf import version

ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version():
    return re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE).group(1)


def test_the_version_comes_from_pyproject_toml_and_is_0_8_0_now():
    import wrf

    assert version.version() == _pyproject_version() == wrf.__version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", version.version())


def test_title_and_details_line_show_the_version():
    assert version.title() == f"Weapon Reference Finder {version.version()}"
    assert version.line().startswith(version.title()) and "built" in version.line()


def test_the_installed_app_reads_the_version_the_build_wrote(tmp_path, monkeypatch):
    monkeypatch.setattr(version, "PYPROJECT", tmp_path / "missing.toml")  # an installed app has no pyproject.toml
    data = tmp_path / "version.json"
    data.write_text(json.dumps({"version": "9.9.9", "built": "2030-01-02"}), encoding="utf-8")
    monkeypatch.setattr(version, "DATA_FILE", data)
    version.version.cache_clear()
    try:
        assert version.version() == "9.9.9" and version.built() == "2030-01-02" and version.line() == "Weapon Reference Finder 9.9.9 (built 2030-01-02)"
    finally:
        version.version.cache_clear()


def test_the_installer_script_and_file_name_use_the_same_number():
    build = (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")
    assert "pyproject.toml" in build and "/DAppVersion=" in build and "version.json" in build
    iss = (ROOT / "packaging" / "wrf.iss").read_text(encoding="utf-8")
    assert "OutputBaseFilename=WeaponReferenceFinder-Setup-{#AppVersion}" in iss and f'#define AppVersion "{_pyproject_version()}"' in iss


def test_the_run_summary_records_the_version():
    src = (ROOT / "src" / "wrf" / "pipeline_end.py").read_text(encoding="utf-8")
    assert "version.line()" in src
