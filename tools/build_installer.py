"""DEVELOPER-ONLY: build the Windows installer (unsigned test build). Run with the build venv (no torch):

    build\venv\Scripts\python tools\build_installer.py

PyInstaller onedir -> add the float16 CLIP files and licence texts (no separate ffmpeg: OpenCV reads the video files) -> Inno Setup (ISCC) -> dist/installer/.
Needs: models/clip/{visual,text}_fp16.onnx + meta.json (tools/export_clip_onnx.py --fp16), Inno Setup 6 installed.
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
    # Qt parts a plain widget window never loads: the 20 MB software OpenGL fallback and Qt's own translations (V1/F2 batch: installer size)
    for junk in ("opengl32sw.dll", "translations"):
        target = DIST / "_internal" / "PySide6" / junk
        shutil.rmtree(target, ignore_errors=True) if target.is_dir() else target.unlink(missing_ok=True)
    lic = DIST / "licenses"
    lic.mkdir()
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
