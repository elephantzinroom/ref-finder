r"""DEVELOPER-ONLY (0.24.1, note Z): a screenshot of the "Check for updates" window, with a made-up version.json answer (nothing is asked from the network).

    python tools/update_window_shot.py <out.png> [new|same|offline]
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from wrf import ui, updates  # noqa: E402

ANSWERS = {
    "new": '{"version": "0.25.0", "date": "2026-12-01", "whats_new": "More guns, new sources and a faster Max search.", "data": {"gun_table": "2026-12-01", "site_list": "2026-11-20"}}',
    "same": '{"version": "%s"}' % updates.installed_versions()["app"],
    "offline": None,
}


def main() -> int:
    out = Path(sys.argv[1])
    kind = sys.argv[2] if len(sys.argv) > 2 else "new"
    app = QApplication.instance() or QApplication([])
    w = ui.MainWindow(runner=lambda g, p, s: None, settings_path=Path(tempfile.mkdtemp()) / "settings.json")
    w._testing_no_exec = True
    w._open_update_window()
    check = updates.compare(ANSWERS[kind])
    # the same function the background thread's answer goes through
    dialog = w._update_dialog
    for child in dialog.findChildren(type(w.go)):
        pass
    table = w._update_table
    table.setRowCount(len(check.rows))
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QLabel, QTableWidgetItem

    for r, row in enumerate(check.rows):
        for c, text in enumerate((row.component, row.status, row.installed, row.available)):
            item = QTableWidgetItem(text)
            if c == 1 and row.status == updates.NEW:
                item.setForeground(QColor("#3fb950"))
            table.setItem(r, c, item)
    for label in dialog.findChildren(QLabel):
        label.setText(check.whats_new if check.reached else "Nothing was sent or changed. Try again when you are online.")
    dialog.resize(640, 300)
    app.processEvents()
    dialog.grab().save(str(out))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
