"""The app's icon (2026-11-14): a retro-rendered M1911 in the logo green, on a transparent background. `data/app_icon.png` (1024 px) is drawn in
About; `data/app_icon.ico` (16 to 256 px) is the icon of the window, the taskbar, the program file and the installer."""

from __future__ import annotations

from pathlib import Path

DATA = Path(__file__).parent / "data"
PNG = DATA / "app_icon.png"
ICO = DATA / "app_icon.ico"
# Windows groups taskbar buttons by this name; without it a copy started from source shows the Python icon in the taskbar
APP_ID = "WeaponReferenceFinder.App"


def use_own_taskbar_icon() -> None:
    """Windows only, and harmless anywhere else: this process shows its own icon in the taskbar."""
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass
