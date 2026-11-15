"""DEVELOPER-ONLY: write THIRD_PARTY_NOTICES.txt for the installer (run by tools/build_installer.py with the build venv's Python).

    build\\venv\\Scripts\\python tools\\build_licenses.py <output folder>

ONE file with one heading per bundled library (name, version, licence, home page, then the library's own licence text), everything installed in the build venv except
the build tools. Notices with obligations come first: the Qt for Python LGPL-3.0 (where the source is, how to replace the libraries) with its full text and the GPL-3.0 it
builds on, the MPL libraries (source), the CLIP model (MIT) and PyInstaller. The window shows only a small "Open-source licences" link in About that opens this file.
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

HEADER = """THIRD-PARTY NOTICES
Weapon Reference Finder bundles the libraries, the program and the model listed below. Their licences apply to them, not to this application.

=== NOTICES WITH OBLIGATIONS ===

Qt for Python (PySide6, Shiboken6, Qt 6) - LGPL-3.0
  The window uses PySide6 under the GNU Lesser General Public License version 3 (also available under GPL-2.0 / GPL-3.0 / commercial terms).
  The libraries are NOT merged into the program: they are separate DLLs and Python extension files in the '_internal\\PySide6' and
  '_internal\\shiboken6' folders. You may replace them with your own build of the same libraries (the program loads them from there).
  Source code: https://code.qt.io/cgit/pyside/pyside-setup.git/  and  https://download.qt.io/official_releases/qt/
  The full LGPL-3.0 and GPL-3.0 texts are below.

Certifi - MPL-2.0 (unmodified; source: https://github.com/certifi/python-certifi)

CLIP model (ViT-B/32, OpenAI weights, stored as ONNX files in the 'models\\clip' folder) - MIT
  Copyright (c) 2021 OpenAI. The text is below. The model is run with onnxruntime (MIT); the tokenizer vocabulary (wrf\\data\\clip_bpe_vocab.txt.gz)
  is OpenAI CLIP's, also MIT.

Python - PSF-2.0 (https://docs.python.org/3/license.html; the full text is below). PyInstaller (the tool that built this folder) is GPL-2.0 with an exception that allows
  the program it builds to be distributed under any licence; its bootloader is part of WeaponReferenceFinder.exe and wrf.exe.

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
    key = (dist.metadata["Name"] or "").lower().replace("_", "-")
    extra = {n.lower() for n in EXTRA_NAMES.get(key, ())}
    for f in dist.files or []:
        parts = f.parts
        name = f.name.lower()
        top_level = len(parts) <= 3 and (len(parts) < 3 or parts[1] == "licenses" or parts[0].endswith(".dist-info"))
        wanted = name in extra or (key == "pypdfium2" and ((len(parts) == 4 and parts[1] == "licenses" and parts[2] == "LICENSES") or "BUILD_LICENSES" in parts))  # (0.24.1: the FULL texts of the libraries PDFium is built with)
        if (top_level or wanted) and (wanted or (any(k in name for k in LICENCE_FILES) and "qt-commercial" not in name and "3rd-party" not in name and "thirdparty" not in name)):
            try:
                data = Path(dist.locate_file(f)).read_bytes()[:EXTRA_CAP.get(key, MAX_TEXT)].decode("utf-8", errors="replace")
            except OSError:
                continue
            out.append((f.name, data))
    return out


# What the package's own metadata gets wrong or leaves out (0.21.1). The licence line is written by hand for these; "Apache-2.0" and "LGPL-3.0" point to the one full text printed below.
LICENCE_OVERRIDE = {
    "opencv-python-headless": "Apache-2.0 (OpenCV itself; the full text is in its third-party file below). The wrapper's build scripts, by Olli-Pekka Heinisuo, are MIT.",
    "flatbuffers": "Apache-2.0 (full text below)",
    "rapidocr-onnxruntime": "Apache-2.0 (full text below). The text-recognition models it loads are PaddleOCR models, also Apache-2.0.",
    "pypdfium2": "Apache-2.0 OR BSD-3-Clause (pypdfium2); it contains PDFium (BSD-3-Clause-style licence of the PDFium Authors) and the libraries PDFium is built with: see below",
    "pyside6-essentials": "LGPL-3.0 (Qt for Python; see the notice at the top and the full text below)",
    "shiboken6": "LGPL-3.0 (Qt for Python; see the notice at the top and the full text below)",
    "scipy": "BSD-3-Clause",
}
# Files of a package that are its licence although their names are filtered out above (OpenCV's third-party notices), and pieces we add (packaging/licenses/)
EXTRA_NAMES = {"opencv-python-headless": ("LICENSE-3RD-PARTY.txt",)}
EXTRA_CAP = {"opencv-python-headless": 400_000}
EXTRA_TEXT_FILES = {"pypdfium2": ("PDFium.txt",)}  # PDFium's own licence and the licences of the libraries it is built with (packaging/licenses/PDFium.txt)


def licence_of(m) -> str:
    name = (m["Name"] or "").lower().replace("_", "-")
    if name in LICENCE_OVERRIDE:
        return LICENCE_OVERRIDE[name]
    return (m.get("License-Expression") or m.get("License") or "").split(chr(10))[0][:80] or next(
        (c.split("::")[-1].strip() for c in (m.get_all("Classifier") or []) if c.startswith("License ::")), "see the licence text below")


def _top_names(d) -> set[str]:
    try:
        text = d.read_text("top_level.txt") or ""
    except OSError:
        text = ""
    names = {t.strip().lower() for t in text.split() if t.strip()}
    # (2026-11-15) no top_level.txt: the package's own top folders from its file list. protobuf installs 'google', PyWavelets 'pywt',
    # so the package name alone left both out of the notices although both ship
    for f in d.files or []:
        top = f.parts[0] if f.parts else ""
        if top and not top.endswith((".dist-info", ".data")) and top not in ("..", "__pycache__") and "." not in top:
            names.add(top.lower())
        elif top.endswith((".py", ".pyd")) and len(f.parts) == 1:
            names.add(top.split(".")[0].lower())
    return names or {(d.metadata["Name"] or "").lower().replace("-", "_")}


def shipped_modules(app_dir: Path | None) -> set[str] | None:
    """The top-level module / folder names of what the installer really contains: the files and folders of its _internal folder and the Python modules PyInstaller
    packed (build/pyi/wrf/PYZ-00.toc). None when there is no build to look at (every installed library is then listed)."""
    import re

    names: set[str] = set()
    internal = (app_dir / "_internal") if app_dir else None
    if internal is not None and internal.is_dir():
        names |= {p.name.lower().split(".")[0] for p in internal.iterdir()}
    for toc in (ROOT / "build" / "pyi" / "wrf").glob("PYZ-*.toc"):
        names |= {m.split(".")[0].lower() for m in re.findall(r"'([A-Za-z0-9_.]+)',", toc.read_text(encoding="utf-8", errors="replace"))}
    return names or None


def bundled(app_dir: Path | None = None) -> list:
    """Every installed library the build contains (not the build tools, and not a library that is installed in the build venv but never imported by the app)."""
    shipped = shipped_modules(app_dir)
    out = []
    for d in md.distributions():
        name = d.metadata["Name"]
        if not name or name.lower() in BUILD_ONLY:
            continue
        if shipped is not None and not (_top_names(d) & shipped):
            continue
        out.append(d)
    return sorted(out, key=lambda d: d.metadata["Name"].lower())


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dists = bundled(out_dir)
    lines = [HEADER, "=== LIBRARIES (one heading each: name, version, licence, link, then its licence text) ===\n"]
    for d in dists:
        m = d.metadata
        lines += ["=" * 78, f"{m['Name']} {m['Version']}", f"Licence: {licence_of(m)}", f"Link: {_home(m)}", "=" * 78]
        key = (m["Name"] or "").lower().replace("_", "-")
        texts = _licence_files(d) + [(n, (ROOT / "packaging" / "licenses" / n).read_text(encoding="utf-8")) for n in EXTRA_TEXT_FILES.get(key, ())]
        for fname, text in texts:
            lines += [f"[{fname}]", text.strip(), ""]
        if not texts:
            if key in LICENCE_OVERRIDE:
                lines += ["(the package carries no licence file; the licence named above applies and its full text is printed once below)", ""]
            else:
                lines += ["(no separate licence file in the package; the licence named above applies)", ""]
    lines += ["=" * 78, "CLIP model (OpenAI ViT-B/32 weights) - MIT", "=" * 78, CLIP_MIT,
              "=" * 78, "Apache License 2.0 (OpenCV, flatbuffers, RapidOCR and the PaddleOCR models, and every library above that names it)", "=" * 78, (ROOT / "packaging" / "licenses" / "Apache-2.0.txt").read_text(encoding="utf-8"),
              "=" * 78, "Python Software Foundation License (the Python runtime inside this program)", "=" * 78, (ROOT / "packaging" / "licenses" / "Python-PSF-2.0.txt").read_text(encoding="utf-8"),
              "=" * 78, "GNU LESSER GENERAL PUBLIC LICENSE 3.0 (Qt for Python / PySide6)", "=" * 78, (ROOT / "packaging" / "licenses" / "LGPL-3.0.txt").read_text(encoding="utf-8"),
              "=" * 78, "GNU GENERAL PUBLIC LICENSE 3.0 (incorporated by the LGPL-3.0)", "=" * 78, (ROOT / "packaging" / "licenses" / "GPL-3.0.txt").read_text(encoding="utf-8")]
    path = out_dir / "THIRD_PARTY_NOTICES.txt"
    path.write_text("\n".join(lines), encoding="utf-8-sig", newline="\r\n")  # BOM + CRLF: Notepad shows it correctly
    return path


if __name__ == "__main__":
    target = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "licenses")
    print(target, round(target.stat().st_size / 1024), "KB")
