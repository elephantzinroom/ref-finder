"""The calm notices of the window and the command line (W1, W2): one style, a muted amber "⚠" line under the option, no pop-ups, the same words in both.

graphic filter off -> a short warning; slow or blocking options -> what they cost; a search engine that limits us -> what it means for the results.
Plain text only (no Qt), so the window, the command line and the run summary use the same sentences.
"""

from __future__ import annotations

from wrf import effort

GRAPHIC_NOTE = "⚠ Results may include graphic content."
PUREREF_TIP = "Tip: in PureRef, select any picture and press Ctrl+Shift+O to open the page it came from."  # (checked by the user on a 0.10.0 board; every picture stores its page address, pur.source_of)
BOARD_TIP = "Tip: select any picture and press Ctrl+Shift+O to open the page it came from."  # the line ON the board (already inside PureRef: no "in PureRef")
DEEP_WARNING = "⚠ Takes much longer and sends many more searches. Using it often can get you temporarily limited by search engines."
LARGE_WARNING = "⚠ Large boards take longer and can use several hundred MB of disk space."
LARGE_BOARD = 120  # a board size above this (or Max) gets the large-board warning
ENGINE_NAMES = {"searxng": "SearXNG", "yandex": "Yandex", "bing": "Bing", "startpage": "Startpage", "brave": "Brave"}
ENGINE_EMPTY = "{engine} {verb} nothing for the first searches and {was} left out of this one."
ENGINE_LIMITING = "{engine} {verb} limiting searches from your connection. Results may be thinner for a while, so try again later."
SEARXNG_LOST = "SearXNG stopped answering during this search, so the rest of it used only the built-in search."
PARTIAL = "Some pictures could not be processed; the board was built from the rest."
NO_ENGINE = ("No search engine answered this time, so this board comes only from the sites the app reads directly and is much thinner than usual. "
             "Try again later; nothing is wrong with your copy of the app.")
PACING_WAIT = ("You've searched a lot in a short time. To avoid being temporarily blocked by search engines, the next search will start in {minutes} "
               "{unit}.")


def slow_option(name: str, minutes: int) -> str:
    """The warning of an option that slows the search (Patents, Small pictures): what it does and the extra time to expect."""
    return f"⚠ {name} makes the search slower: expect about {minutes} more minutes."


def warnings(deep: bool = False, board_size: int = 0) -> list[str]:
    """The warnings for the options chosen (board_size 0 = Max), in the order the window shows them."""
    out = []
    if deep:
        out.append(DEEP_WARNING)
    if board_size == 0 or board_size > LARGE_BOARD:
        out.append(LARGE_WARNING)
    return out


def _who(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def engine_notices(health: dict | None) -> list[str]:
    """ONE sentence for all the search engines that were skipped this run because they limited us (captcha, HTTP 429, answers unrelated to the search):
    "Brave and Bing are limiting searches ...", and ONE for those left out because they returned nothing (R24). An empty list when none did."""
    health = {e: s for e, s in (health or {}).items() if not str(s).lower().strip().endswith(": stopped")}  # (0.28) an engine that was only left because the user pressed Stop is no news
    limiting, empty = [], []
    for engine, status in (health or {}).items():
        s = str(status).lower()
        if s.startswith("skipped") and any(w in s for w in ("captcha", "block", "429", "unrelated")):
            limiting.append(ENGINE_NAMES.get(engine, engine.title()))
        elif s.startswith("skipped") and "no results" in s:
            empty.append(ENGINE_NAMES.get(engine, engine.title()))
    out = []
    lost = "stopped answering" in str((health or {}).get("searxng", "")).lower()
    health = {e: s for e, s in (health or {}).items() if e != "searxng"}  # (0.27) the extra engine is not one of the built-in ones: it never makes "no engine answered"
    skipped = [e for e, s in (health or {}).items() if str(s).lower().startswith("skipped")]
    if health and len(skipped) == len(health):  # every engine is out (H2): say plainly why the board is thin
        out.append(NO_ENGINE)
    if limiting:
        out.append(ENGINE_LIMITING.format(engine=_who(limiting), verb="is" if len(limiting) == 1 else "are"))
    if empty:
        out.append(ENGINE_EMPTY.format(engine=_who(empty), verb="returned", was="was" if len(empty) == 1 else "were"))  # (0.28: "Startpage and Bing ... were left out")
    if lost:
        out.append(SEARXNG_LOST)
    return out


def pacing_message(seconds: float) -> str:
    minutes = max(1, int(-(-seconds // 60)))
    return PACING_WAIT.format(minutes=minutes, unit="minute" if minutes == 1 else "minutes")


def deep_extra(board_size: int) -> str:
    return f"about {effort.extra_minutes(board_size)} more minutes"
