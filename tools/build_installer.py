"""DEVELOPER-ONLY: build the Windows installer (unsigned test build). Run with the build venv (no torch):

    build\venv\Scripts\python tools\build_installer.py

PyInstaller onedir -> add the float16 CLIP files, the LGPL ffmpeg and licence texts -> Inno Setup (ISCC) -> dist/installer/.
Needs: models/clip/{visual,text}_fp16.onnx + meta.json (tools/export_clip_onnx.py --fp16), the BtbN LGPL-shared ffmpeg unpacked at
build/downloads/ffmpeg/x/*/ (see docs/PLAN_PACKAGING.md), Inno Setup 6 installed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "WeaponReferenceFinder"


def run(cmd, **kw):
    print(">", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def main() -> int:
    t0 = time.time()
    # a release never ships a hijacked seed: every seed's front page is read once (tools/check_seeds.py; spam.py); a hijacked one stops the build
    checked = subprocess.run([sys.executable, str(ROOT / "tools" / "check_seeds.py"), "--fail"], cwd=ROOT)
    if checked.returncode:
        print("A seed is hijacked: remove it from regions.toml (and add it to [blocked.hijacked]), then build again.")
        return 1
    shutil.rmtree(ROOT / "dist", ignore_errors=True)
    # V0: the version number lives in pyproject.toml only; the installed app has no pyproject.toml, so the number and the build date go into a data file
    import json
    import re

    ver = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE).group(1)
    (ROOT / "src" / "wrf" / "data" / "version.json").write_text(json.dumps({"version": ver, "built": time.strftime("%Y-%m-%d")}) + "\n", encoding="utf-8")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", ROOT / "dist", "--workpath", ROOT / "build" / "pyi",
         ROOT / "packaging" / "wrf.spec"], cwd=ROOT / "packaging")
    # the site list the user may edit sits next to the exe
    (DIST / "config").mkdir()
    shutil.copy(ROOT / "config" / "sites.toml", DIST / "config" / "sites.toml")
    # the model: float16-stored files only, loaded from disk (no download)
    clip = DIST / "models" / "clip"
    clip.mkdir(parents=True)
    for name in ("visual_fp16.onnx", "text_fp16.onnx", "meta.json"):
        shutil.copy(ROOT / "models" / "clip" / name, clip / name)
    # LGPL ffmpeg (shared build): the program, ffprobe and the DLLs next to them, plus the licence text
    ff_src = next((ROOT / "build" / "downloads" / "ffmpeg" / "x").glob("*"))
    ff = DIST / "ffmpeg"
    ff.mkdir()
    for f in (ff_src / "bin").iterdir():
        if f.name != "ffplay.exe":
            shutil.copy(f, ff / f.name)
    lic = DIST / "licenses"
    lic.mkdir()
    shutil.copy(ff_src / "LICENSE.txt", lic / "ffmpeg-LICENSE.txt")
    (lic / "ffmpeg-SOURCE.txt").write_text(
        "FFmpeg is licensed under the LGPL 3 or later (this build: --enable-version3, no --enable-gpl, no nonfree). The ffmpeg program and\n"
        "its DLLs in the 'ffmpeg' folder are unmodified builds from https://github.com/BtbN/FFmpeg-Builds (win64-lgpl-shared). FFmpeg\n"
        "source code: https://ffmpeg.org/download.html . You may replace the DLLs with your own build of the same libraries.\n", encoding="utf-8")
    # third-party licences: the combined file (every bundled library, the CLIP weights, notices for Qt for Python and FFmpeg) and the LGPL / GPL texts
    sys.path.insert(0, str(ROOT / "tools"))
    import build_licenses

    print(build_licenses.build(lic))
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        shutil.copy(ROOT / "packaging" / "licenses" / name, lic / name)
    iscc = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe"
    run([iscc, f"/DAppVersion={ver}", ROOT / "packaging" / "wrf.iss"])
    print(f"built in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
