# PyInstaller spec: onedir, no UPX. Build with tools/build_installer.py (run from the build venv, which has NO torch).
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
hidden = collect_submodules("wrf") + collect_submodules("yt_dlp") + collect_submodules("scenedetect") + ["pywt", "regex"] + collect_submodules("rapidocr_onnxruntime") + ["shapely", "pyclipper", "yaml", "six"]  # OCR for render logo bars (ocr_games.py)
datas = [("../src/wrf/data", "wrf/data")] + collect_data_files("rapidocr_onnxruntime")  # its ONNX models and config  # config/sites.toml is copied next to the exe by tools/build_installer.py (users may edit it)
excludes = ["torch", "torchvision", "torchaudio", "open_clip", "timm", "sympy", "tkinter", "matplotlib", "IPython", "pytest",
            "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml"]


def analysis(script):
    return Analysis([script], pathex=["../src"], datas=datas, hiddenimports=hidden, excludes=excludes, noarchive=False)


gui, cli = analysis("wrf_gui.py"), analysis("wrf_cli.py")
MERGE((gui, "wrf_gui", "wrf-gui"), (cli, "wrf_cli", "wrf"))
exe_gui = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name="WeaponReferenceFinder", console=False, upx=False)
exe_cli = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name="wrf", console=True, upx=False)
coll = COLLECT(exe_gui, gui.binaries, gui.datas, exe_cli, cli.binaries, cli.datas, name="WeaponReferenceFinder", upx=False)
