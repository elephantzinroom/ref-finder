"""The calm notices of the window and the command line (W1, W2): one style, a muted amber "⚠" line under the option, no pop-ups, the same words in both.

graphic filter off -> a short warning; slow or blocking options -> what they cost; a search engine that limits us -> what it means for the results.
Plain text only (no Qt), so the window, the command line and the run summary use the same sentences.
"""

from __future__ import annotations

from wrf import effort

GRAPHIC_NOTE = "⚠ Results may include graphic content."
DEEP_WARNING = "⚠ Takes much longer and sends many more searches. Using it often can get you temporarily limited by search engines."
LARGE_WARNING = "⚠ Large boards take longer and can use several hundred MB of disk space."
VIDEO_WARNING = "⚠ Makes each search considerably slower (often 10-15 extra minutes)."
VIDEO_ON = "Video frames are on, so this search will take longer than usual."
LARGE_BOARD = 120  # a board size above this (or Max) gets the large-board warning
ENGINE_NAMES = {"yandex": "Yandex", "bing": "Bing", "startpage": "Startpage", "brave": "Brave"}
ENGINE_LIMITING = "{engine} {verb} limiting searches from your connection. Results may be thinner for a while, so try again later."
PACING_WAIT = ("You've searched a lot in a short time. To avoid being temporarily blocked by search engines, the next search will start in {minutes} "
               "{unit}.")


def slow_option(name: str, minutes: int) -> str:
    """The warning of an option that slows the search (Video frames, Patents, Small pictures): what it does and the extra time to expect."""
    return f"⚠ {name} makes the search slower: expect about {minutes} more minutes."


def warnings(deep: bool = False, board_size: int = 0, video: bool = False) -> list[str]:
    """The warnings for the options chosen (board_size 0 = Max), in the order the window shows them."""
    out = []
    if deep:
        out.append(DEEP_WARNING)
    if board_size == 0 or board_size > LARGE_BOARD:
        out.append(LARGE_WARNING)
    if video:
        out.append(VIDEO_WARNING)
    return out


def engine_notices(health: dict | None) -> list[str]:
    """ONE sentence for all the search engines that were skipped this run because they limited us (captcha, HTTP 429, answers unrelated to the search):
    "Brave and Bing are limiting searches ...". An empty list when none did."""
    names = []
    for engine, status in (health or {}).items():
        s = str(status).lower()
        if s.startswith("skipped") and any(w in s for w in ("captcha", "block", "429", "unrelated")):
            names.append(ENGINE_NAMES.get(engine, engine.title()))
    if not names:
        return []
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return [ENGINE_LIMITING.format(engine=who, verb="is" if len(names) == 1 else "are")]


def pacing_message(seconds: float) -> str:
    minutes = max(1, int(-(-seconds // 60)))
    return PACING_WAIT.format(minutes=minutes, unit="minute" if minutes == 1 else "minutes")


def deep_extra(board_size: int) -> str:
    return f"about {effort.extra_minutes(board_size)} more minutes"
