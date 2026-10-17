"""DEVELOPER-ONLY: write THIRD_PARTY_LICENSES.txt for the installer (run by tools/build_installer.py with the build venv's Python).

    build\\venv\\Scripts\\python tools\\build_licenses.py <output folder>

Lists every library that is bundled (everything installed in the build venv except the build tools), its version, licence and home page, then
the full texts: LGPL-3.0 (Qt for Python / PySide6, FFmpeg) and the GPL-3.0 it builds on, the CLIP model's MIT licence, and each library's own
licence file. Notices with obligations (LGPL: where the source is and how to replace the libraries; MPL: source) come first.
"""

from __future__ import annotations

import importlib.metadata as md
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_ONLY = {"altgraph", "pefile", "pyinstaller", "pyinstaller-hooks-contrib", "pip", "pip-licenses", "prettytable", "pywin32-ctypes",
              "setuptools", "wcwidth", "wrf"}
MAX_TEXT = 120_000  # bytes of one library's licence text (huge third-party notices are cut with a pointer)
LICENCE_FILES = ("licen", "copying", "notice")

HEADER = """THIRD-PARTY SOFTWARE AND MODEL LICENCES
Weapon Reference Finder bundles the libraries, the program and the model listed below. Their licences apply to them, not to this application.

=== NOTICES WITH OBLIGATIONS ===

Qt for Python (PySide6, Shiboken6, Qt 6) - LGPL-3.0
  The window uses PySide6 under the GNU Lesser General Public License version 3 (also available under GPL-2.0 / GPL-3.0 / commercial terms).
  The libraries are NOT merged into the program: they are separate DLLs and Python extension files in the '_internal\\PySide6' and
  '_internal\\shiboken6' folders. You may replace them with your own build of the same libraries (the program loads them from there).
  Source code: https://code.qt.io/cgit/pyside/pyside-setup.git/  and  https://download.qt.io/official_releases/qt/
  The full LGPL-3.0 and GPL-3.0 texts are below.

FFmpeg - LGPL-3.0 or later
  The video feature uses an unmodified FFmpeg build (BtbN FFmpeg-Builds, win64-lgpl-shared; configured with --enable-version3 and without
  --enable-gpl or --enable-nonfree). The program and its DLLs are in the 'ffmpeg' folder next to the application and can be replaced
  with your own build of the same libraries. FFmpeg source code: https://ffmpeg.org/download.html  Build scripts: https://github.com/BtbN/FFmpeg-Builds
  (see also licenses\\ffmpeg-SOURCE.txt). The LGPL-3.0 text is below. The OpenCV wheel also contains an FFmpeg library under the LGPL-2.1.

Certifi, tqdm - MPL-2.0 (unmodified; source: https://github.com/certifi/python-certifi, https://github.com/tqdm/tqdm)

CLIP model (ViT-B/32, OpenAI weights, stored as ONNX files in the 'models\\clip' folder) - MIT
  Copyright (c) 2021 OpenAI. The text is below. The model is run with onnxruntime (MIT); the tokenizer vocabulary (wrf\\data\\clip_bpe_vocab.txt.gz)
  is OpenAI CLIP's, also MIT.

Python - PSF-2.0 (https://docs.python.org/3/license.html). PyInstaller (the tool that built this folder) is GPL-2.0 with an exception that allows
  the program it builds to be distributed under any licence; its bootloader is part of WeaponReferenceFinder.exe and wrf.exe.

yt-dlp - The Unlicense (public domain). Downloading a video is the user's responsibility under that site's terms.
"""

CLIP_MIT = """MIT License

Copyright (c) 2021 OpenAI

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the
"Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""


def _home(meta) -> str:
    return meta.get("Home-page") or next((u.split(",", 1)[-1].strip() for u in (meta.get_all("Project-URL") or [])), "") or ""


def _licence_files(dist: md.Distribution) -> list[tuple[str, str]]:
    """(file name, text) of the package's own top-level licence files."""
    out = []
    for f in dist.files or []:
        parts = f.parts
        name = f.name.lower()
        top_level = len(parts) <= 3 and (len(parts) < 3 or parts[1] == "licenses" or parts[0].endswith(".dist-info"))
        if top_level and any(k in name for k in LICENCE_FILES) and "qt-commercial" not in name and "3rd-party" not in name and "thirdparty" not in name:
            try:
                data = Path(dist.locate_file(f)).read_bytes()[:MAX_TEXT].decode("utf-8", errors="replace")
            except OSError:
                continue
            out.append((f.name, data))
    return out


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dists = sorted((d for d in md.distributions() if d.metadata["Name"] and d.metadata["Name"].lower() not in BUILD_ONLY),
                   key=lambda d: d.metadata["Name"].lower())
    lines = [HEADER, "=== BUNDLED LIBRARIES (name, version, licence, home page) ===\n"]
    for d in dists:
        m = d.metadata
        lic = (m.get("License-Expression") or m.get("License") or "").split("\n")[0][:80] or next(
            (c.split("::")[-1].strip() for c in (m.get_all("Classifier") or []) if c.startswith("License ::")), "see the licence text below")
        lines.append(f"  {m['Name']} {m['Version']}  -  {lic}  -  {_home(m)}")
    lines += ["", "=== LICENCE TEXTS ===", "", "-" * 78, "GNU LESSER GENERAL PUBLIC LICENSE 3.0 (Qt for Python / PySide6, FFmpeg)", "-" * 78,
              (ROOT / "packaging" / "licenses" / "LGPL-3.0.txt").read_text(encoding="utf-8"), "-" * 78,
              "GNU GENERAL PUBLIC LICENSE 3.0 (incorporated by the LGPL-3.0)", "-" * 78,
              (ROOT / "packaging" / "licenses" / "GPL-3.0.txt").read_text(encoding="utf-8"), "-" * 78,
              "CLIP model (OpenAI) - MIT", "-" * 78, CLIP_MIT]
    for d in dists:
        for fname, text in _licence_files(d):
            lines += ["-" * 78, f"{d.metadata['Name']} {d.metadata['Version']} - {fname}", "-" * 78, text.strip(), ""]
    path = out_dir / "THIRD_PARTY_LICENSES.txt"
    path.write_text("\n".join(lines), encoding="utf-8-sig", newline="\r\n")  # BOM + CRLF: Notepad shows it correctly
    return path


if __name__ == "__main__":
    target = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "licenses")
    print(target, round(target.stat().st_size / 1024), "KB")
