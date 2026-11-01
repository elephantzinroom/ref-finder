"""Debug report: one row per candidate picture (kept AND rejected) in <output>/debug.csv, and the run's full log in <output>/debug_log.txt.

Every stage tells the current Trace what it decided about a picture (`drop`), the scoring stage hands over every CLIP score, and the end of the
run says where each picture ended up and which rule decided it. Without a Trace in place (debug off, tests) every call does nothing.
Columns v_<stage>: "ok", "DROP: <why>" or empty (the picture never got that far). UTF-8 with BOM so Excel and Notepad show every script.
"""

from __future__ import annotations

import csv
import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import fields
from pathlib import Path

from wrf import runfiles

CSV_NAME = "debug.csv"
LOG_NAME = "debug_log.txt"
# the order a picture meets the checks in; a picture dropped at one stage is "ok" for every stage before it and empty after it
PIPE = ("stock", "airsoft", "game", "safety", "name_rival", "size_reported", "cut", "download", "size", "blur", "dedupe", "gate", "type",
        "accessory", "collage", "consensus", "wrong_gun")
VERDICT_COLUMNS = ("stock", "airsoft", "game", "safety", "name_rival", "gate", "type", "accessory", "blur", "size", "dedupe", "cut", "download")
# a stage name used by the callers -> the column it is reported in
COLUMN = {"size_reported": "size", "collage": "accessory", "consensus": "name_rival", "wrong_gun": "name_rival"}
ORDER_OF = {name: i for i, name in enumerate(PIPE)}


def _short(text) -> str:
    return " ".join(str(text or "").split())[:200]


class Trace:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.alias: dict[str, str] = {}
        self.lines: list[str] = []
        self.started = time.monotonic()
        self._lock = threading.Lock()

    # -- rows -------------------------------------------------------------------------------------
    def _row(self, cand) -> dict:
        with self._lock:
            key = None
            for url in (cand.image_url, cand.fallback_url, cand.original_url):
                if url and url in self.alias:
                    key = self.alias[url]
                    break
            if key is None:
                key = cand.image_url
                self.rows[key] = {"cand": cand, "verdict": {}, "scores": {}, "final": None, "scored": False}
            for url in (cand.image_url, cand.fallback_url, cand.original_url):
                if url:
                    self.alias.setdefault(url, key)
            return self.rows[key]

    def found(self, cands) -> None:
        for c in cands:
            self._row(c)

    def drop(self, items, stage: str, why: str = "") -> None:
        """`items`: candidates or image records. The first drop of a picture is the one that counts."""
        for it in items:
            row = self._row(getattr(it, "candidate", it))
            row["verdict"].setdefault(stage, f"DROP: {why or stage}")

    def drop_each(self, pairs, stage: str) -> None:
        """pairs: (item, why)."""
        for it, why in pairs:
            self.drop([it], stage, why)

    # -- scores -----------------------------------------------------------------------------------
    def scores(self, records) -> None:
        from wrf import sorter

        for r in records:
            row = self._row(r.candidate)
            s = r.scores
            flat = {"width": r.width, "height": r.height}
            for f in fields(s):
                v = getattr(s, f.name)
                if isinstance(v, dict):
                    flat.update({f"{f.name}_{k}": x for k, x in v.items()})
                elif isinstance(v, (int, float)):
                    flat[f.name] = v
            flat["view_ortho"], flat["view_side"] = sorter.ortho_prob(s), sorter.side_prob(s)
            row["scores"].update(flat)
            row["scored"] = True

    def type_probs(self, records, probs, kinds) -> None:
        for r, p in zip(records, probs):
            self._row(r.candidate)["scores"].update({f"type_{k}": float(p[i]) for i, k in enumerate(kinds)})

    def final(self, record, section: str, kept: str, rule: str) -> None:
        self._row(record.candidate)["final"] = (section, kept, rule)

    # -- log --------------------------------------------------------------------------------------
    def log(self, text: str) -> None:
        with self._lock:
            self.lines.append(f"[{time.monotonic() - self.started:7.1f}s] {text}")

    # -- output -----------------------------------------------------------------------------------
    @staticmethod
    def _verdicts(row: dict) -> dict[str, str]:
        v = row["verdict"]
        first = min((ORDER_OF[k] for k in v if k in ORDER_OF), default=None)
        everything = row["scored"] and first is None
        out = {c: "" for c in VERDICT_COLUMNS}
        for stage in PIPE:
            col = COLUMN.get(stage, stage)
            if col not in out:
                continue
            if stage in v:
                if not out[col].startswith("DROP"):
                    out[col] = v[stage]
            elif not out[col] and (everything or (first is not None and ORDER_OF[stage] < first)):
                out[col] = "ok"
        return out

    @staticmethod
    def _why_not_final(row: dict) -> str:
        v = row["verdict"]
        if v:
            stage = min(v, key=lambda k: ORDER_OF.get(k, 99))
            return f"{stage}: {v[stage]}"
        return "not reached (the run ended before this picture was judged)"

    def write(self, out_dir: Path, stem: str | None = None) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        score_cols: list[str] = []
        for row in self.rows.values():
            for k in row["scores"]:
                if k not in score_cols:
                    score_cols.append(k)
        head = ["query", "provider", "page_url", "image_url", "title", "domain", *[f"v_{c}" for c in VERDICT_COLUMNS],
                *[f"s_{c}" for c in score_cols], "final_section", "kept", "deciding_rule", "query_pattern", "also_found_by"]
        with open(out_dir / runfiles.name(stem, "debug_csv"), "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(head)
            for row in self.rows.values():
                c = row["cand"]
                verdicts = self._verdicts(row)
                section, kept, rule = row["final"] or ("", "no", self._why_not_final(row))
                w.writerow([_short(c.query), c.source, c.page_url or "", c.image_url, _short(c.title), c.domain,
                            *[verdicts[x] for x in VERDICT_COLUMNS],
                            *[("" if row["scores"].get(k) is None else f"{row['scores'][k]:.4g}") for k in score_cols], section, kept, rule, c.pattern, " ; ".join(dict.fromkeys(c.also_found))])
        (out_dir / runfiles.name(stem, "debug_log")).write_text("\n".join(self.lines) + "\n", encoding="utf-8-sig")


class _Null:
    """Does nothing: debug off."""

    def __getattr__(self, name):
        return lambda *a, **k: None


_CURRENT: Trace | None = None
_NULL = _Null()


def current():
    return _CURRENT if _CURRENT is not None else _NULL


class _LogHandler(logging.Handler):
    def __init__(self, trace: Trace):
        super().__init__(logging.DEBUG)
        self.trace = trace

    def emit(self, record) -> None:
        self.trace.log(f"{record.levelname} {record.name}: {record.getMessage()}")


@contextmanager
def tracing(enabled: bool):
    """pipeline.run wraps itself in this; yields the Trace (or None when debug is off)."""
    global _CURRENT
    if not enabled:
        yield None
        return
    t = Trace()
    handler = _LogHandler(t)
    root = logging.getLogger()
    root.addHandler(handler)
    _CURRENT = t
    try:
        yield t
    finally:
        root.removeHandler(handler)
        _CURRENT = None
