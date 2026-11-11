"""(0.28.6) The offline bar and answer, and the \"not perfect\" notice."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from wrf import connectivity, ui, ui_offline


def window(tmp_path):
    QApplication.instance() or QApplication([])
    return ui.MainWindow(runner=lambda g, p, s: None, settings_path=tmp_path / "s.json")


def test_the_notice_is_exact_and_hidden_during_a_run(tmp_path):
    w = window(tmp_path)
    w.show()
    assert w.notice_label.text().endswith("Results will include some errors. Please review each board.") and w.notice_label.isVisible()
    w._set_busy(True)
    assert not w.notice_label.isVisible()
    w._set_busy(False)
    assert w.notice_label.isVisible()
    w.close()


def test_a_search_started_offline_is_not_started_and_is_no_error(tmp_path, monkeypatch):
    w = window(tmp_path)
    w.show()
    monkeypatch.setattr(connectivity, "windows_online", lambda: False)
    monkeypatch.setattr(connectivity, "dns_works", lambda *a, **k: False)
    w.box.setText("Glock 17")
    w.start()
    assert w._worker is None and "No internet connection" in w.status.text() and "Something went wrong" not in w.status.text()
    assert "Connect to the internet and press Search again." in w.status.text()
    assert not w.details_button.isVisible() and not w.bar.isVisible()
    w.close()


def test_the_offline_bar_follows_the_network_and_disables_search(tmp_path):
    w = window(tmp_path)
    w.show()
    w._info = None
    w._offline = True
    w.offline_bar.setVisible(True)
    w._set_busy(False)
    assert not w.go.isEnabled()
    w._set_busy(True)
    assert w.go.isEnabled()  # Cancel stays usable
    assert ui_offline.OFFLINE_BAR == "You're offline. Search will work again once you're connected."
    w.close()
