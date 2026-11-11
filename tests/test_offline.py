"""(0.28, item 26) No internet: say so, write what exists, and remember nothing."""

import json
import time

import pytest

from wrf import connectivity, pipeline, runctl, runfiles, ui_text
from wrf.providers.fixtures import FixturesProvider, fixture_scorer


def test_one_dead_site_among_working_ones_is_not_offline(monkeypatch):
    monkeypatch.setattr(connectivity, "offline_now", lambda: True)
    ctl = runctl.RunControl()
    ctl.net_ok()
    ctl.net_fail()
    ctl._net_fail_since = time.monotonic() - 5  # only 5 s of errors
    ctl.net_fail()
    assert not ctl.offline
    ctl.net_ok()  # an answer resets the clock
    ctl.net_fail()
    assert ctl._net_fail_since is not None and not ctl.offline


def test_errors_for_ten_seconds_and_the_system_agrees_means_offline(monkeypatch):
    monkeypatch.setattr(connectivity, "offline_now", lambda: True)
    ctl = runctl.RunControl()
    ctl.net_ok()
    ctl.net_fail()
    ctl._net_fail_since = time.monotonic() - 11
    ctl.net_fail()
    assert ctl.offline and ctl.cancelled and ctl.reason == "internet connection lost" and not ctl.teaches()


def test_the_system_saying_connected_keeps_the_run_going(monkeypatch):
    monkeypatch.setattr(connectivity, "offline_now", lambda: False)  # a dead site or two, the connection is fine
    ctl = runctl.RunControl()
    ctl.net_ok()
    ctl.net_fail()
    ctl._net_fail_since = time.monotonic() - 30
    ctl.net_fail()
    assert not ctl.offline and not ctl.cancelled


def test_start_offline_does_not_start(monkeypatch):
    monkeypatch.setattr(connectivity, "windows_online", lambda: False)
    monkeypatch.setattr(connectivity, "dns_works", lambda *a, **k: False)
    with pytest.raises(connectivity.NoInternet, match="No internet connection"):
        connectivity.check_start()
    monkeypatch.setattr(connectivity, "dns_works", lambda *a, **k: True)  # Windows is unsure, a name resolves: it starts
    connectivity.check_start()
    monkeypatch.setattr(connectivity, "windows_online", lambda: True)
    monkeypatch.setattr(connectivity, "dns_works", lambda *a, **k: False)
    connectivity.check_start()  # Windows says connected: nothing more is asked, the first request is the proof


class Dropping(FixturesProvider):
    """The connection is lost during the run (after the first search)."""

    def search(self, query, site=None, limit=50):
        out = super().search(query, site=site, limit=limit)
        ctl = runctl.current()
        ctl.net_seen = True
        ctl.offline = True
        ctl.cancel("internet connection lost")
        return out


class Never(FixturesProvider):
    def search(self, query, site=None, limit=50):
        ctl = runctl.current()
        ctl.offline = True
        ctl.cancel("internet connection lost")
        return []


def test_connection_lost_mid_run_writes_the_board_and_says_so(tmp_path):
    report = pipeline.run("Glock 17", Dropping(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=20, debug=True)
    assert report.offline and runfiles.find(report.out_dir, "summary").is_file()
    head, rows = ui_text.finish_rows(report)
    assert "internet connection was lost" in " ".join([head] + [t for _, t in rows]).lower()
    assert not any("engine" in t.lower() or "specific name" in t.lower() for _, t in rows) and "specific name" not in head


def test_nothing_is_learned_from_a_lost_connection(tmp_path):
    store = tmp_path / "learned.json"
    pipeline.run("Glock 17", Dropping(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=20, learned_path=store)
    assert not store.exists() or not json.loads(store.read_text(encoding="utf-8")).get("regions")


def test_nothing_answered_at_all_is_no_internet_not_a_result(tmp_path):
    with pytest.raises(connectivity.NoInternet):
        pipeline.run("Glock 17", Never(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=20)
