"""(2026-12-16) Install from the update prompt: only a signed notice offers it, only the project's GitHub installer is downloaded, and only a
file with the signed SHA-256 is kept. No network: httpx.MockTransport stands in for GitHub."""

import hashlib
import json
import sys
from pathlib import Path

import httpx
import pytest

from wrf import ed25519, updates

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sign_update  # noqa: E402

SECRET = bytes(range(32))  # a test key, not the owner's
PUBLIC = ed25519.public_key(SECRET).hex()
LINK = "https://github.com/elephantzinroom/ref-finder/releases/download/v9.9.9/WeaponReferenceFinder-Setup-9.9.9.exe"
BLOB = b"MZ" + b"installer bytes " * 5000
SHA = hashlib.sha256(BLOB).hexdigest()


def notice(**change) -> dict:
    data = {"version": "9.9.9", "date": "2026-12-20", "whats_new": "x", "url": "https://github.com/elephantzinroom/ref-finder/releases/latest",
            "installer": LINK, "sha256": SHA, **change}
    data["signature"] = ed25519.sign(SECRET, updates.signed_bytes(data)).hex()
    return data


def test_a_signed_notice_names_its_installer():
    assert updates.installer_of(notice(), PUBLIC) == (LINK, SHA)


def test_an_unsigned_or_changed_notice_offers_no_installer():
    data = notice()
    assert updates.installer_of(data) == ("", "")  # (signed with the test key, not the owner's)
    for key, value in (("installer", LINK.replace("9.9.9.exe", "9.9.8.exe")), ("sha256", "0" * 64), ("version", "9.9.8")):
        assert updates.installer_of({**data, key: value}, PUBLIC) == ("", "")
    assert updates.installer_of({k: v for k, v in data.items() if k != "signature"}, PUBLIC) == ("", "")
    assert updates.installer_of({**data, "signature": "zz"}, PUBLIC) == ("", "")


@pytest.mark.parametrize("link", ["https://evil.example/WeaponReferenceFinder-Setup-9.9.9.exe", "https://github.com/someone/else/releases/x.exe",
                                  "http://github.com/elephantzinroom/ref-finder/releases/x.exe", LINK.replace(".exe", ".zip")])
def test_a_signed_notice_with_a_foreign_or_non_exe_link_offers_no_installer(link):
    assert updates.installer_of(notice(installer=link), PUBLIC) == ("", "")


def test_the_published_file_is_parsed_and_the_unsigned_one_still_shows_the_notice():
    raw = json.dumps(notice())
    update = updates.parse(raw)
    assert update.version == "9.9.9" and update.installer == "" and update.url  # (not the owner's key: the notice, without Install)
    check = updates.compare(raw, {"app": "1.0.0", "gun_table": "-", "site_list": "-", "blocklist": "-"})
    assert check.reached and check.rows[0].status == updates.NEW and check.installer == ""


def _transport(body=BLOB, status=200, redirect_to="https://release-assets.githubusercontent.com/x/setup.exe", seen=None):
    def handler(request):
        if seen is not None:
            seen.append(str(request.url))
        if request.url.host == "github.com" and redirect_to:
            return httpx.Response(302, headers={"location": redirect_to})
        return httpx.Response(status, content=body, headers={"content-length": str(len(body))})
    return httpx.MockTransport(handler)


def test_the_installer_is_downloaded_through_githubs_redirect_and_checked(tmp_path):
    seen, moved = [], []
    path = updates.download_installer(LINK, SHA, tmp_path, progress=lambda d, t: moved.append((d, t)), transport=_transport(seen=seen))
    assert path.read_bytes() == BLOB and path.name == "WeaponReferenceFinder-Setup-9.9.9.exe"
    assert seen[0] == LINK and "githubusercontent" in seen[-1] and moved[-1] == (len(BLOB), len(BLOB))
    assert [p.name for p in tmp_path.iterdir()] == [path.name]  # (no .part left)


def test_a_file_that_does_not_match_is_deleted_and_not_installed(tmp_path):
    with pytest.raises(updates.InstallFailed, match="did not match"):
        updates.download_installer(LINK, SHA, tmp_path, transport=_transport(body=BLOB + b"!"))
    assert list(tmp_path.iterdir()) == []


def test_a_redirect_to_another_site_downloads_nothing(tmp_path):
    with pytest.raises(updates.InstallFailed, match="unexpected site"):
        updates.download_installer(LINK, SHA, tmp_path, transport=_transport(redirect_to="https://evil.example/setup.exe"))
    assert list(tmp_path.iterdir()) == []


def test_an_error_page_cancel_and_no_connection_are_plain_sentences(tmp_path):
    with pytest.raises(updates.InstallFailed, match="HTTP 404"):
        updates.download_installer(LINK, SHA, tmp_path, transport=_transport(status=404))
    with pytest.raises(updates.Cancelled):
        updates.download_installer(LINK, SHA, tmp_path, cancelled=lambda: True, transport=_transport())

    def offline(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(updates.InstallFailed, match="no internet"):
        updates.download_installer(LINK, SHA, tmp_path, transport=httpx.MockTransport(offline))
    with pytest.raises(updates.InstallFailed, match="no usable installer"):
        updates.download_installer("https://evil.example/x.exe", SHA, tmp_path, transport=_transport())
    assert list(tmp_path.iterdir()) == []


def test_only_an_installed_copy_can_install_itself(tmp_path):
    exe = tmp_path / "WeaponReferenceFinder.exe"
    exe.write_bytes(b"")
    assert not updates.can_install(str(exe), frozen=True)  # (the portable zip: no uninstaller)
    (tmp_path / "unins000.exe").write_bytes(b"")
    assert updates.can_install(str(exe), frozen=True)
    assert not updates.can_install(str(exe), frozen=False)  # (run from the source code)


def test_the_installer_runs_silently_and_reopens_the_app():
    cmd = updates.installer_command(Path("C:/t/setup.exe"))
    assert "/SILENT" in cmd and "/FROMAPP=1" in cmd and "/VERYSILENT" not in cmd
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "wrf.iss").read_text(encoding="utf-8")
    assert "Check: FromApp" in iss and "{param:FROMAPP|0}" in iss


def test_the_signing_tool_writes_a_file_the_app_accepts(tmp_path, monkeypatch):
    installer = tmp_path / "WeaponReferenceFinder-Setup-9.9.9.exe"
    installer.write_bytes(BLOB)
    monkeypatch.setattr(updates, "PUBLIC_KEY", PUBLIC)
    data = sign_update.build(SECRET, installer, "  More   guns. ", "9.9.9", "2026-12-20", {"site_list": "2026-12-16"})
    assert data["installer"] == LINK and data["sha256"] == SHA and data["whats_new"] == "More guns." and data["data"] == {"site_list": "2026-12-16"}
    assert updates.installer_of(json.loads(json.dumps(data))) == (LINK, SHA)
    monkeypatch.setattr(updates, "PUBLIC_KEY", "00" * 32)
    with pytest.raises(SystemExit, match="does not belong"):
        sign_update.build(SECRET, installer, "x", "9.9.9", "2026-12-20")


def test_the_owners_public_key_is_a_valid_key():
    assert ed25519._decompress(bytes.fromhex(updates.PUBLIC_KEY)) is not None
