"""Control of one run: Stop, the time budget, and waits that always say what they are waiting for.

One RunControl exists per run (window or command line). It is shared with the code that waits (download delays, page-fetch delays, search
engine delays) so that:
  * Stop (the window's Stop button, Ctrl+C on the command line, closing the window) interrupts every wait within a quarter of a second and the
    loops that make requests stop asking for more; the pipeline then sorts and writes what it already has ("stopped early");
  * the run has a time budget; when it is used up the optional rest (more searching, downloading, page reading) is dropped the same way;
  * every wait of 3 s or more is announced in the status line ("waiting for site forum.example.org, 20 s") so the app never looks frozen.
Without a RunControl in place the helpers behave like plain sleeps, so modules stay usable (and testable) on their own.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager

NORMAL_BUDGET = 20 * 60  # seconds a run may take before the optional rest is dropped (0.21.2: Max too: the whole run is limited to about 20 minutes)
LONG_BUDGET = 45 * 60  # the Deeper search only


def budget_for(deep: bool) -> int:
    """The whole-run time limit: about 20 minutes (a normal board and Max), 45 for the Deeper search. When it is hit the board is built from what is done."""
    return LONG_BUDGET if deep else NORMAL_BUDGET
PHASE_SHARE = {"search": 0.55, "download": 0.75, "expand": 0.80}  # (0.27) the share of the budget by which a phase must be over: what is left is the work that cannot be cut (picture checks, CLIP,
# writing the board, about 10 minutes for a big board), so a whole run stays inside about 23 minutes (the Colt 1911 run of 0.27 took 26: search 850 s, then everything after it)
OFFLINE_AFTER = 10.0  # seconds of connection errors with nothing answered before the system is asked whether the connection is gone (0.28)
OFFLINE_AT_START = 3.0  # ... when nothing has been answered yet in this run
SITE_WAIT_SHARE = 0.4  # one site may use at most this share of the budget in polite waiting
SAY_EVERY = 20.0  # seconds before the same site's wait is announced again
ANNOUNCE_AFTER = 3.0  # waits shorter than this are not announced


class RunControl:
    def __init__(self, budget: float = NORMAL_BUDGET, reporter: Callable[[str], None] | None = None):
        self.started = time.monotonic()
        self.budget = budget
        self.reporter = reporter
        self._cancel = threading.Event()
        self.reason = ""  # why the run ended early: "stopped by the user" / "time budget used up"
        self.waited: dict[str, float] = {}  # host -> seconds of polite waiting in this run (the summary names the slowest sites when the time limit is hit)
        self.skipped_sites: dict[str, str] = {}  # host -> why nothing more was asked from it (did not answer / long wait)
        self.wikimedia_slowed = False  # (0.28) Wikimedia said 429 and was left alone for the rest of the run (and for hours after it)
        self.wikimedia_slowed = False  # (0.28) Wikimedia said 429 and was left alone for the rest of the run (and for hours after it)
        self.offline = False  # (0.28) the internet connection was lost (or never there): the run is ended, writes what it has and teaches nothing
        self.net_seen = False  # a request was answered at least once in this run
        self.kill_at: float | None = None  # (0.28) "Close" during a run: the worker process is ended at this time (monotonic), whatever it is doing
        self.last_message = ""  # the last status line (the percent where the connection was lost)
        self._net_fail_since: float | None = None
        self._lock = threading.Lock()

    # -- stopping ---------------------------------------------------------------------------------
    def cancel(self, reason: str = "stopped by the user") -> None:
        with self._lock:
            if not self._cancel.is_set():
                self.reason = reason
                self._cancel.set()
        self.say("stopping: finishing what was already found")

    def kill_in(self, seconds: float) -> None:
        """The window is closing: the worker gets `seconds` to hand back what it has, then it is ended."""
        self.kill_at = time.monotonic() + seconds

    def teaches(self) -> bool:
        """(0.28) False for a run that was stopped, hit the time limit or lost the connection: it saw only part of the web, so nothing it did is remembered (learned sites, rejected pictures, query learning, site notes)."""
        return not (self._cancel.is_set() or self.offline)

    def net_ok(self) -> None:
        """A request was answered (any answer, also an error page): the connection works."""
        self.net_seen = True
        self._net_fail_since = None

    def net_fail(self) -> None:
        """A request failed with a connection error. When nothing has been answered for OFFLINE_AFTER seconds AND the system confirms there is no connection (Windows + one DNS lookup), the run ends as
        \"connection lost\"; one dead site among working ones never does (net_ok resets the clock)."""
        now = time.monotonic()
        if self._net_fail_since is None:
            self._net_fail_since = now
            return
        if now - self._net_fail_since < (OFFLINE_AFTER if self.net_seen else OFFLINE_AT_START) or self.offline or self._cancel.is_set():
            return
        from wrf import connectivity

        if connectivity.offline_now():
            self.offline = True
            self.cancel("internet connection lost")
        else:
            self._net_fail_since = None

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def time_left(self) -> float:
        return self.budget - self.elapsed()

    def phase_over(self, phase: str) -> bool:
        """(0.27) True when the share of the budget set for `phase` (PHASE_SHARE) has passed. Only that phase stops; the run is not cancelled and says nothing about it."""
        return self.elapsed() > self.budget * PHASE_SHARE.get(phase, 1.0)

    def stop_requested(self, phase: str | None = None) -> bool:
        """True when the user pressed Stop or the time budget is used up (the second one is noted as the reason). Optional work stops then. With a `phase`: also when that phase's share has passed."""
        if self._cancel.is_set() or (phase is not None and self.phase_over(phase)):
            return True
        if self.time_left() <= 0:
            self.cancel("time budget used up")
            return True
        return False

    def grace(self, seconds: float) -> bool:
        """(0.27) The time budget was used up: give `seconds` more for the last must-do step (reading the Internet Archive documents already downloaded). Not after Stop."""
        with self._lock:
            if not (self._cancel.is_set() and self.reason == "time budget used up"):
                return False
            self._cancel.clear()
            self.reason = ""
            self.budget = self.elapsed() + seconds
            return True

    def site_budget(self) -> float:
        """Seconds of polite waiting one site may use in this run."""
        return max(0.0, min(self.time_left(), self.budget * SITE_WAIT_SHARE))

    def skip_site(self, host: str, why: str) -> None:
        with self._lock:
            self.skipped_sites.setdefault(host, why)

    # -- saying what is going on --------------------------------------------------------------------
    def say(self, text: str) -> None:
        if not text.startswith("stopping"):
            self.last_message = text
        if self.reporter is not None:
            try:
                self.reporter(text)
            except Exception:  # a broken status line must never stop a run
                pass

    # -- waiting ----------------------------------------------------------------------------------
    def sleep(self, seconds: float, what: str = "") -> bool:
        """Wait `seconds` in quarter-second slices; returns False when the wait was cut short by Stop. Announces waits of 3 s or more."""
        left, announced = max(0.0, seconds), 0
        while left > 0:
            if self._cancel.is_set():
                return False
            if seconds >= ANNOUNCE_AFTER and what and announced % 20 == 0:  # every 5 s
                self.say(f"waiting for {what}, {left:.0f} s")
            announced += 1
            step = min(0.25, left)
            time.sleep(step)
            left -= step
            self._waited(what, step)
        return True

    def _waited(self, what: str, seconds: float) -> None:
        if what.startswith("site "):
            host = what[5:].strip()
            self.waited[host] = self.waited.get(host, 0.0) + seconds

    def slowest(self, n: int = 4) -> list[tuple[str, int]]:
        """[(host, seconds waited)] of the sites this run waited for longest (at least 10 s)."""
        return [(h, round(s)) for h, s in sorted(self.waited.items(), key=lambda kv: -kv[1])[:n] if s >= 10]

    def _first_say(self, what: str) -> bool:
        """(0.26) One line per site per wait: the same wait of the same site is not announced again within SAY_EVERY seconds, however many downloads wait for it at once."""
        now = time.monotonic()
        said = self.__dict__.setdefault("_said", {})
        if now - said.get(what, -1e9) < SAY_EVERY:
            return False
        said[what] = now
        return True

    async def asleep(self, seconds: float, what: str = "") -> bool:
        left, announced = max(0.0, seconds), 0
        while left > 0:
            if self._cancel.is_set():
                return False
            if seconds >= ANNOUNCE_AFTER and what and announced % 20 == 0 and self._first_say(what):
                self.say(f"waiting for {what}, {left:.0f} s")
            announced += 1
            step = min(0.25, left)
            await asyncio.sleep(step)
            left -= step
            self._waited(what, step)
        return True


_CURRENT: RunControl | None = None
_ARMED: RunControl | None = None
_LOCK = threading.Lock()


def current() -> RunControl:
    """The control of the run in progress, or a fresh idle one (plain sleeps, never cancelled) when none is."""
    return _CURRENT if _CURRENT is not None else RunControl(budget=10**9)


def arm(budget: float = NORMAL_BUDGET) -> RunControl:
    """Create the control of the NEXT run before it starts (the window does this so Stop works from the first moment)."""
    global _ARMED
    with _LOCK:
        _ARMED = RunControl(budget=budget)
        return _ARMED


def disarm() -> None:
    """Forget an armed control that no run took (a window runner that did not go through pipeline.run)."""
    global _ARMED
    with _LOCK:
        _ARMED = None


@contextmanager
def running(reporter: Callable[[str], None], budget: float):
    """pipeline.run wraps itself in this: it takes the armed control (or makes one), connects the status line and makes it current."""
    global _CURRENT, _ARMED
    with _LOCK:
        if _ARMED is None and _CURRENT is not None:  # nested (the command line wraps the run in a control of its own)
            nested = _CURRENT
        else:
            nested = None
    if nested is not None:
        yield nested
        return
    with _LOCK:
        control = _ARMED or RunControl(budget=budget)
        _ARMED = None
        control.budget = budget
        control.reporter = reporter
        _CURRENT = control
    try:
        yield control
    finally:
        with _LOCK:
            if _CURRENT is control:
                _CURRENT = None
