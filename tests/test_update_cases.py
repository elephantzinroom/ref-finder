"""(0.28, item 24) Every case of the update check against the real test server on this PC (tools/update_test_server.py): the message names the cause."""

import os
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from wrf import config, updates, version

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import update_test_server as srv  # noqa: E402


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def check(server, case):
    srv.STATE["case"] = case
    return updates.check_now(url=server + "/version.json", installed={"app": version.version(), "gun_table": "2026-11-06", "site_list": "2026-11-06", "blocklist": "2026-11-06"})


def test_newer_same_and_older(server):
    assert check(server, "newer").rows[0].status == updates.NEW and check(server, "newer").reached
    assert check(server, "same").rows[0].status == updates.UP_TO_DATE
    assert check(server, "older").rows[0].status == updates.UP_TO_DATE  # a dev build ahead of the file


@pytest.mark.parametrize("case,cause", [("bad_json", updates.BAD_ANSWER), ("no_version", updates.BAD_ANSWER), ("404", updates.NOT_FOUND), ("error", updates.SERVER_ERROR)])
def test_the_failures_name_their_cause(server, case, cause):
    c = check(server, case)
    assert not c.reached and c.cause == cause and c.problem == updates.CAUSE_TEXT[cause] and c.problem != "Couldn't check for updates. Try again when you're online."


def test_a_slow_server_times_out(server, monkeypatch):
    monkeypatch.setattr(updates, "TIMEOUT", 0.5)
    c = check(server, "slow")
    assert c.cause == updates.TIMED_OUT and "too long" in c.problem


def test_nothing_listening_is_offline_and_the_placeholder_is_not_set_up():
    c = updates.check_now(url="http://127.0.0.1:9/version.json")
    assert c.cause == updates.OFFLINE_CAUSE and c.detail
    c2 = updates.check_now()  # the placeholder address of this build
    assert c2.cause == updates.NOT_SET and c2.problem == "Update check isn't set up in this build."


def test_the_environment_variable_overrides_the_address(monkeypatch):
    monkeypatch.delenv(config.VERSION_URL_ENV, raising=False)
    assert config.version_url() == config.VERSION_URL
    monkeypatch.setenv(config.VERSION_URL_ENV, "http://127.0.0.1:8765/version.json")
    assert config.version_url() == "http://127.0.0.1:8765/version.json"
