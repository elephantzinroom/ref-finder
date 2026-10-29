"""'about 8-12 min left' next to the progress bar (R31), no Qt.

Before a run: the typical time of the last runs with similar settings (same Deeper search, board size within a factor of 2, scaled by the board size), or the rough
default of effort.py on the first run. During the run: the stages of the pipeline (searching, downloading, ... writing) start at about the same share of the total
every time; when the current stage began later (or earlier) than that share says, the whole estimate is scaled by the same factor. The result is a range, never a
single number. A small history of finished runs (the last HISTORY_MAX) is kept with the settings."""

from __future__ import annotations

import statistics

from wrf import effort

STAGES = ("searching", "downloading", "checking", "looking", "removing", "classifying", "sorting", "writing")
SHARE = {"searching": 0.0, "downloading": 0.30, "checking": 0.42, "looking": 0.45, "removing": 0.57, "classifying": 0.58, "sorting": 0.78, "writing": 0.93}  # share of the total at which a stage begins (rough, first run)
HISTORY_MAX = 12
SPREAD = (0.8, 1.25)  # the low and the high end of the range


def stage_of(message: str) -> str | None:
    for stage in STAGES:
        if message.startswith(stage):
            return stage
    return None


def similar(history: list[dict], board: int, deep: bool, video: bool) -> list[dict]:
    out = []
    for h in history:
        try:
            ok = bool(h["deep"]) == deep and bool(h.get("video")) == video and 0.5 <= (h["board"] or 300) / (board or 300) <= 2.0 and h["seconds"] > 0
        except (KeyError, TypeError, ZeroDivisionError):
            ok = False
        if ok:
            out.append(h)
    return out


def guess_seconds(board: int, deep: bool, video: bool, history: list[dict]) -> float:
    """The total time to expect, in seconds."""
    runs = similar(history, board, deep, video)
    if runs:
        return statistics.median(h["seconds"] * ((board or 300) / (h["board"] or 300)) ** 0.5 for h in runs)  # (a bigger board costs less than proportionally: searching is the same)
    seconds = effort.estimate_minutes(board, deep) * 60.0
    return seconds + (600 if video else 0)


def range_text(low: float, high: float) -> str:
    """'about 8-12 min left', 'about 3 min left', 'less than a minute left'."""
    if high < 60:
        return "less than a minute left"
    a, b = max(1, round(low / 60)), max(1, round(high / 60))
    return f"about {a} min left" if a == b else f"about {a}–{b} min left"


class Eta:
    def __init__(self, board: int, deep: bool, video: bool, history: list[dict], now: float):
        self.board, self.deep, self.video = board, deep, video
        self.start = now
        self.total = guess_seconds(board, deep, video, history)
        runs = similar(history, board, deep, video)
        self.share = dict(SHARE)
        for stage in STAGES:  # the shares the earlier runs showed
            seen = [h["stage_start"][stage] / h["seconds"] for h in runs if stage in (h.get("stage_start") or {})]
            if seen:
                self.share[stage] = statistics.median(seen)
        self.stage_start: dict[str, float] = {}
        self.stage = ""

    def message(self, message: str, now: float) -> None:
        """A progress message: the stage it names starts now (once)."""
        stage = stage_of(message)
        if stage and stage not in self.stage_start:
            self.stage_start[stage] = now - self.start
        if stage:
            self.stage = stage

    def remaining(self, now: float) -> tuple[float, float]:
        elapsed = now - self.start
        total = self.total
        expected = self.share.get(self.stage, 0.0) * self.total
        if self.stage and expected > 30 and self.stage in self.stage_start:
            total = self.total * max(0.5, min(3.0, self.stage_start[self.stage] / expected))  # the stage began later / earlier than usual: the rest takes as much longer / shorter
        left = max(30.0, total - elapsed)
        return left * SPREAD[0], left * SPREAD[1]

    def text(self, now: float) -> str:
        return range_text(*self.remaining(now))

    def record(self, now: float) -> dict:
        """The history entry of this run (kept with the settings)."""
        return {"board": self.board, "deep": self.deep, "video": self.video, "seconds": round(now - self.start), "stage_start": {k: round(v) for k, v in self.stage_start.items()}}


def keep(history: list[dict], entry: dict) -> list[dict]:
    return (list(history) + [entry])[-HISTORY_MAX:]
