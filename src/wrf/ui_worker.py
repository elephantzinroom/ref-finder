"""The worker thread of the window and the default runner (the real pipeline with the built-in search). Re-exported by ui.py."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QThread, Signal

from wrf import precheck, settings
from wrf.pipeline import RunReport, run

Runner = Callable[[str, Callable[[str], None], settings.Settings], RunReport]

def default_runner(gun: str, progress: Callable[[str], None], prefs: settings.Settings) -> RunReport:
    from wrf.__main__ import make_provider

    from dataclasses import asdict

    from wrf import runctl, supervised

    options = dict(board_size=prefs.board_size, allow=list(prefs.allow) + (['patents'] if prefs.patents in ('both', 'only') else []) + (['pdf_link'] if prefs.pdf == 'link' else []), deep=prefs.deep, debug=prefs.debug,
                   patents_only=prefs.patents == "only")
    with runctl.running(progress, runctl.budget_for(bool(prefs.deep))) as control:  # the window's Stop button cancels this control; the worker process is told
        return supervised.run(gun, "builtin", options, progress, folders={"prefs": asdict(prefs)}, control=control)

_RUNNING: set = set()  # a search thread is kept referenced until it has finished: Qt aborts the whole program if a running QThread is destroyed


class Worker(QThread):
    progress = Signal(str)
    finished_ok = Signal(object)  # RunReport
    failed = Signal(str)
    not_a_gun = Signal(str, list)  # (the typed name, up to 3 close gun names)
    no_patents = Signal(str)  # (the typed name) "Patents only" and the app has no patents for the gun
    blocked = Signal(str)  # (the typed name) a search that is never made (homemade / illegal-trade weapons and parts)

    def __init__(self, runner: Runner, gun: str, prefs: settings.Settings):
        super().__init__()
        self._runner, self._gun, self._prefs = runner, gun, prefs

    def start(self, *args) -> None:
        _RUNNING.add(self)
        self.finished.connect(lambda: _RUNNING.discard(self))
        super().start(*args)

    def run(self) -> None:  # runs in the worker thread
        try:
            self.finished_ok.emit(self._runner(self._gun, self.progress.emit, self._prefs))
        except precheck.NoPatents as exc:
            self.no_patents.emit(exc.name)
        except precheck.BlockedName as exc:
            self.blocked.emit(exc.name)
        except precheck.NotAGun as exc:
            self.not_a_gun.emit(exc.name, exc.suggestions)
        except Exception as exc:  # shown as a plain message, never a traceback
            self.failed.emit(str(exc) or type(exc).__name__)
