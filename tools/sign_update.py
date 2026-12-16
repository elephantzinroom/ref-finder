"""Write the signed version.json for a release (2026-12-16): the app offers Install only for a file signed with the owner's key.

    python tools/sign_update.py --key <private key file> --installer dist/installer/WeaponReferenceFinder-Setup-1.0.3.exe
                                --whats-new "One line." [--base tools/update_gist/version.json] [--out version.json]

The key file holds the 32-byte Ed25519 private key as hex (lines starting with # are notes). It stays on the owner's PC: never in this
repository, never on GitHub. The installer's link is the release asset's address on GitHub; its SHA-256 is computed from the file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wrf import config, ed25519, updates, version  # noqa: E402


def read_key(path: Path) -> bytes:
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    key = bytes.fromhex(lines[0]) if lines else b""
    if len(key) != 32:
        raise SystemExit(f"{path}: not an Ed25519 private key (32 bytes as hex)")
    return key


def build(key: bytes, installer: Path, whats_new: str, ver: str, date: str, data_versions: dict | None = None) -> dict:
    if ed25519.public_key(key).hex() != updates.PUBLIC_KEY:
        raise SystemExit("this key does not belong to the public key in src/wrf/updates.py: the app would refuse the file")
    sha = hashlib.sha256(installer.read_bytes()).hexdigest()
    tag = f"v{ver}"
    data = {
        "version": ver,
        "date": date,
        "whats_new": " ".join(whats_new.split()),
        "url": config.DOWNLOAD_URL,
        "installer": f"{config.SOURCE_URL}/releases/download/{tag}/{installer.name}",
        "sha256": sha,
    }
    if data_versions:
        data["data"] = data_versions  # the data files' dates for the update check window, kept from the last notice
    data["signature"] = ed25519.sign(key, updates.signed_bytes(data)).hex()
    assert updates.installer_of(data) == (data["installer"], sha)
    return data


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--key", required=True, type=Path)
    ap.add_argument("--installer", required=True, type=Path)
    ap.add_argument("--whats-new", required=True)
    ap.add_argument("--version", default=version.version())
    ap.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--base", type=Path, help="the last version.json: its data dates are kept")
    ap.add_argument("--out", type=Path, default=Path("version.json"))
    args = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version) or args.version not in args.installer.name:
        raise SystemExit(f"version {args.version} does not match the installer {args.installer.name}")
    base = json.loads(args.base.read_text(encoding="utf-8-sig")).get("data") if args.base else None
    data = build(read_key(args.key), args.installer, args.whats_new, args.version, args.date, base)
    args.out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{args.out}: version {data['version']}, sha256 {data['sha256'][:16]}..., signed")


if __name__ == "__main__":
    main()
