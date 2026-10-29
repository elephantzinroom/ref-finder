"""Weapon Reference Finder."""

from wrf.version import version as _version

__version__ = _version()

from wrf import imagesafe as _imagesafe  # noqa: E402

_imagesafe.limit_pillow()  # R27: the pixel limit of every picture the app opens  # one source: pyproject.toml (wrf/version.py)
