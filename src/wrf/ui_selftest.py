"""`WeaponReferenceFinder.exe --selftest "Glock 17" [--out result.json]`: type the gun into the real window, press Go, wait for the run, write a
JSON result (time, sections, errors, the sentence the window showed) and quit. For checking an installed build without anyone clicking: the
window, the worker thread and the real pipeline all run; the dialogs that need a person are answered "No" and no other program is started."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from wrf import launch, runfiles


def attach(app, window, gun: str, out: Path | None) -> None:
    started = time.monotonic()
    open_real = "--selftest-open" in sys.argv  # also open the board for real (PureRef) from this window, to check how it is started
    if not open_real:
        window._open_board = lambda path: True  # do not start PureRef during a self-test
    window._ask_pureref = lambda text: None  # the PureRef-missing message is answered OK
    window._ask_open_failed = lambda count: False  # the "Open the list?" question is answered No
    window._ask_open_manuals = lambda count, linked_in="": False
    window._ask_pick = lambda choices: choices[0]  # "Did you mean?": the first (default) choice

    def finished(report, error: str | None) -> None:
        result = {"gun": gun, "ok": error is None, "seconds": round(time.monotonic() - started), "error": error,
                  "window_text": window.status.text(), "window_title": window.windowTitle(), "details_first_lines": window.details.toPlainText().splitlines()[:6]}
        result["env_inherited"] = sorted(k for k in os.environ if k.upper().startswith(launch._PREFIXES))  # what the program itself runs with
        result["env_for_other_programs"] = sorted(k for k in launch.clean_env() if k.upper().startswith(launch._PREFIXES))  # what PureRef gets: none
        result["path_entries_removed"] = len(os.environ.get("PATH", "").split(os.pathsep)) - len(launch.clean_env().get("PATH", "").split(os.pathsep))
        if report is not None:
            result.update(partial=bool(getattr(report, "partial", False)), crash_recovered=bool(getattr(report, "crash_recovered", False)), restart_seconds=getattr(report, "restart_seconds", None), resumed_queries=getattr(report, "resumed", 0), stopped_early=report.stopped_early, placed=report.placed, extra=report.board_cut, sections=report.sections, timings={k: round(v) for k, v in report.timings.items()},
                          failed_downloads=len(report.failed), pur_mb=round(report.pur_path.stat().st_size / 1e6, 1) if report.pur_path else None,
                          output_folder=str(report.out_dir), cache_mb=round(report.cache_mb, 1), patent_note=report.patent_note)
        text = json.dumps(result, ensure_ascii=False, indent=1)
        if out is not None:
            Path(out).write_text(text, encoding="utf-8")
        else:
            print(text)
        app.quit()

    window.filter_checks["attachments"].setChecked("--selftest-attachments" in sys.argv)  # an opt-in too: ticked only when asked
    window.patents_box.setCurrentIndex(0 if "--selftest-patents" in sys.argv else 1)  # Photos + patents only when asked, else Photos only (the mode is remembered between runs)
    window.on_finished = finished
    if "--selftest-stop" in sys.argv:  # the Stop button, pressed N seconds into the run (an installed-build check of the worker process)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(int(float(sys.argv[sys.argv.index("--selftest-stop") + 1]) * 1000), lambda: window.go.click())
    window.box.setText(gun)
    window.go.click()  # exactly what a click on "Go" does


def parse(argv: list[str]) -> tuple[str | None, Path | None]:
    gun = argv[argv.index("--selftest") + 1] if "--selftest" in argv and argv.index("--selftest") + 1 < len(argv) else None
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv and argv.index("--out") + 1 < len(argv) else None
    return gun, out


