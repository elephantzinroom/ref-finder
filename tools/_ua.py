"""DEVELOPER-ONLY: the User-Agent of the developer scripts. The project address comes from ONE place, config.CONTACT_URL (read as text, so a script needs no import of the app)."""

import re
from pathlib import Path

CONTACT_URL = re.search(r'^CONTACT_URL = "([^"]+)"', (Path(__file__).resolve().parents[1] / "src" / "wrf" / "config.py").read_text(encoding="utf-8"), re.M).group(1)


def ua(name: str, what: str) -> str:
    return f"{name} (+{CONTACT_URL}; {what})"
