"""`WeaponReferenceFinder.exe --selftest "Glock 17" [--out result.json]`: type the gun into the real window, press Go, wait for the run, write a
JSON result (time, sections, errors, the sentence the window showed) and quit. For checking an installed build without anyone clicking: the
window, the worker thread and the real pipeline all run; the dialogs that need a person are answered "No" and no other program is started."""

from __future__ import annotations

import json
import time
from pathlib import Path


def attach(app, window, gun: str, out: Path | None) -> None:
    started = time.monotonic()
    window._open_board = lambda path: True  # do not start PureRef during a self-test
    window._ask_open_failed = lambda count: False  # the "Open the list?" question is answered No

    def finished(report, error: str | None) -> None:
        result = {"gun": gun, "ok": error is None, "seconds": round(time.monotonic() - started), "error": error,
                  "window_text": window.status.text(), "details_first_lines": window.details.toPlainText().splitlines()[:6]}
        if report is not None:
            result.update(placed=report.placed, extra=report.board_cut, sections=report.sections, timings={k: round(v) for k, v in report.timings.items()},
                          failed_downloads=len(report.failed), pur_mb=round(report.pur_path.stat().st_size / 1e6, 1) if report.pur_path else None,
                          output_folder=str(report.out_dir), cache_mb=round(report.cache_mb, 1))
        text = json.dumps(result, ensure_ascii=False, indent=1)
        if out is not None:
            Path(out).write_text(text, encoding="utf-8")
        else:
            print(text)
        app.quit()

    window.on_finished = finished
    window.box.setText(gun)
    window.go.click()  # exactly what a click on "Go" does


def parse(argv: list[str]) -> tuple[str | None, Path | None]:
    gun = argv[argv.index("--selftest") + 1] if "--selftest" in argv and argv.index("--selftest") + 1 < len(argv) else None
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv and argv.index("--out") + 1 < len(argv) else None
    return gun, out


