"""The app's icon (2026-11-14): the files ship with the app, and About, the window, the program file and the installer all use them."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from wrf import app_icon

ROOT = Path(__file__).resolve().parents[1]


def test_the_icon_files_are_there_and_hold_every_size():
    png = Image.open(app_icon.PNG)
    assert png.size == (1024, 1024) and png.mode == "RGBA" and png.getpixel((0, 0))[3] == 0  # transparent background
    ico = Image.open(app_icon.ICO)
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= set(ico.info["sizes"])


def test_the_program_files_and_the_installer_carry_the_icon():
    spec = (ROOT / "packaging" / "wrf.spec").read_text(encoding="utf-8")
    assert spec.count('icon="../src/wrf/data/app_icon.ico"') == 2  # the window program and the command-line program
    assert "SetupIconFile=..\\src\\wrf\\data\\app_icon.ico" in (ROOT / "packaging" / "wrf.iss").read_text(encoding="utf-8")
    assert "data/app_icon.png" in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_about_draws_the_icon():
    from PySide6.QtWidgets import QApplication

    from wrf.ui_about import Logo

    QApplication.instance() or QApplication([])

    assert not Logo().picture.isNull()


def test_the_taskbar_name_never_fails():
    app_icon.use_own_taskbar_icon()  # (twice is fine)
    app_icon.use_own_taskbar_icon()
