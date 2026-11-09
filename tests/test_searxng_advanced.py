"""Advanced > SearXNG (0.27): the checks against a fake local server (found, not running, no JSON, connected, dies mid-run), the combined search and the two windows."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from wrf import notices, searxng_check
from wrf.models import Candidate
from wrf.providers.combined import CombinedProvider
from wrf.providers.searxng import SearXNGProvider


class Fake:
    """A SearXNG on a free local port. mode: json | html | forbidden. `die_after`: answers that many searches, then closes."""

    def __init__(self, mode="json", die_after=None):
        self.mode, self.die_after, self.count = mode, die_after, 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                fake.count += 1
                if fake.mode == "forbidden":
                    self.send_response(403)
                    self.end_headers()
                    return
                if fake.mode == "html":
                    body = b"<html>hello</html>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                else:
                    body = json.dumps({"results": [{"img_src": f"http://img.example/{fake.count % 3}.jpg", "url": "http://page.example/p", "title": "SearXNG hit"},
                                                   {"img_src": "http://img.example/shared.jpg", "url": "http://page.example/q", "title": "shared"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                if fake.die_after is not None and fake.count >= fake.die_after:
                    threading.Thread(target=fake.stop, daemon=True).start()

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except OSError:
            pass


@pytest.fixture
def fake():
    made = []

    def make(*a, **k):
        made.append(Fake(*a, **k))
        return made[-1]

    yield make
    for f in made:
        f.stop()


def test_connection_states(fake):
    ok, html, forbidden = fake("json"), fake("html"), fake("forbidden")
    assert searxng_check.probe(ok.url) == searxng_check.OK
    assert searxng_check.probe(html.url) == searxng_check.NO_JSON
    assert searxng_check.probe(forbidden.url) == searxng_check.NO_JSON
    dead = fake("json")
    dead.stop()
    assert searxng_check.probe(dead.url) == searxng_check.NOT_RUNNING
    assert searxng_check.probe("ftp://nope") == searxng_check.BAD_ADDRESS
    assert searxng_check.probe(ok.url.replace("http://", "")) == searxng_check.OK  # "127.0.0.1:8888" without http:// is accepted


def test_docker_or_podman_and_the_containers_are_found_and_only_an_existing_one_is_started():
    assert searxng_check.find_tool(lambda n: "x" if n == "podman" else None) == "podman"
    assert searxng_check.find_tool(lambda n: None) == ""
    calls = []

    def run(args):
        calls.append(args)
        return "searxng\tsearxng/searxng:latest\trunning\nredis\tredis:7\trunning\nmy-sx\tdocker.io/searxng/searxng\texited\n"

    found = searxng_check.list_containers("docker", run)
    assert [(c.name, c.running) for c in found] == [("searxng", True), ("my-sx", False)]
    assert calls == [["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.State}}"]]
    started = []
    assert searxng_check.start_container("docker", "my-sx", lambda a: started.append(a) or "") is True
    assert started == [["docker", "start", "my-sx"]]  # `start` only: never run / pull / create
    assert not searxng_check.start_container("docker", "--rm", lambda a: "") and not searxng_check.start_container("", "x", lambda a: "")
    assert searxng_check.list_containers("docker", lambda a: None) == []  # a failing program is just "nothing found"


def test_the_status_page_lines(fake):
    f = fake("html")
    s = searxng_check.check(f.url, which=lambda n: "d" if n == "docker" else None, run=lambda a: "sx\tsearxng\texited\n")
    lines = dict(searxng_check.summary(s))
    assert lines["Docker / Podman"] == "Docker found" and "stopped" in lines["SearXNG container"] and "JSON output is off" in lines["Connection"]


def _builtin(urls):
    class B:
        name = "builtin"
        query_delay = 0.0

        def search(self, q, site=None, limit=50, **kw):
            return [Candidate(u, "http://b.example/p", "b.example", None, None, "builtin") for u in urls]

        def usable(self):
            return True

        def health(self):
            return {"yandex": "ok (1 requests, 2 results)"}

        def close(self):
            pass

    return B()


def test_searxng_results_join_the_builtin_ones_once(fake):
    f = fake("json")
    p = CombinedProvider(_builtin(["http://img.example/shared.jpg", "http://b.example/1.jpg"]), SearXNGProvider(base_url=f.url))
    urls = [c.image_url for c in p.search("glock 17")]
    assert urls[:2] == ["http://img.example/shared.jpg", "http://b.example/1.jpg"]  # the built-in answers first
    assert len(urls) == len(set(urls)) and any(u.startswith("http://img.example/") and "shared" not in u for u in urls)
    assert p.health()["searxng"].startswith("ok") and "yandex" in p.health()


def test_searxng_that_dies_in_the_middle_of_a_run_is_left_out_and_the_run_goes_on(fake):
    f = fake("json", die_after=2)  # answers the first search (2 requests: two result pages), then goes away
    p = CombinedProvider(_builtin(["http://b.example/1.jpg"]), SearXNGProvider(base_url=f.url))
    first = p.search("a")
    assert len(first) > 1
    import time

    time.sleep(0.3)
    for _ in range(3):
        assert [c.image_url for c in p.search("b")][0] == "http://b.example/1.jpg"  # the built-in search carries on
    h = p.health()
    assert h["searxng"].startswith("skipped") and "stopped answering" in h["searxng"]
    assert notices.SEARXNG_LOST in notices.engine_notices(h)
    assert notices.NO_ENGINE not in notices.engine_notices(h)  # the built-in engines are fine
    assert p.usable()


def test_searxng_that_was_never_there_costs_the_run_nothing(fake):
    f = fake("json")
    f.stop()
    p = CombinedProvider(_builtin(["http://b.example/1.jpg"]), SearXNGProvider(base_url=f.url))
    assert [c.image_url for c in p.search("a")] == ["http://b.example/1.jpg"]
    p.search("b")
    assert "stopped answering" in p.health()["searxng"]


def test_the_settings_remember_the_choice():
    from wrf import settings

    s = settings.Settings(searxng_on=1, searxng_url="  ", advanced_warned=1).clamp()
    assert s.searxng_on is True and s.searxng_url == "http://localhost:8888" and s.advanced_warned is True
    assert settings.Settings().searxng_on is False


# -- the windows ------------------------------------------------------------------------------------------
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from wrf import settings, ui_advanced  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_the_warning_opens_continue_after_ten_seconds(app):
    w = ui_advanced.AdvancedWarning(None)
    assert not w.continue_button.isEnabled() and w.continue_button.text() == "Continue (10)"
    for _ in range(9):
        w.tick()
    assert not w.continue_button.isEnabled() and w.continue_button.text() == "Continue (1)"
    w.tick()
    assert w.continue_button.isEnabled() and w.continue_button.text() == "Continue" and not w.timer.isActive()


def test_the_warning_is_shown_the_first_time_only(app):
    prefs, saved = settings.Settings(), []
    first = ui_advanced.open_advanced(prefs, lambda: saved.append(1), None, execute=False)
    assert isinstance(first, ui_advanced.AdvancedWarning)
    prefs.advanced_warned = True
    page = ui_advanced.open_advanced(prefs, lambda: saved.append(1), None, execute=False)
    assert isinstance(page, ui_advanced.AdvancedDialog)


def test_the_page_follows_the_status(app):
    prefs, saved = settings.Settings(), []
    page = ui_advanced.AdvancedDialog(prefs, lambda: saved.append(prefs.searxng_on))
    page.show()
    S, C = searxng_check.Status, searxng_check.Container
    page.show_status(S("", [], searxng_check.NOT_RUNNING, "http://localhost:8888"))
    assert not page.start_button.isEnabled() and not page.use_box.isEnabled() and not page.json_line.isVisible()
    page.show_status(S("docker", [C("sx", False)], searxng_check.NOT_RUNNING, "http://localhost:8888"))
    assert page.start_button.isEnabled() and not page.use_box.isEnabled()
    page.show_status(S("docker", [C("sx", True)], searxng_check.NO_JSON, "http://localhost:8888"))
    assert page.json_line.isVisible() and page.json_line.text() == "formats: [html, json]" and not page.start_button.isEnabled()
    page.copy_button.click()
    assert QApplication.clipboard().text() == "formats: [html, json]"
    page.show_status(S("docker", [C("sx", True)], searxng_check.OK, "http://localhost:8888"))
    assert page.use_box.isEnabled() and not page.json_line.isVisible()
    page.use_box.setChecked(True)
    assert prefs.searxng_on is True and saved[-1] is True
    assert "AGPL-3.0" in ui_advanced.FOOTER and "isn't part of this app" in ui_advanced.FOOTER


def test_connect_uses_the_address_and_saves_it(app, fake):
    f = fake("json")
    prefs = settings.Settings()
    page = ui_advanced.AdvancedDialog(prefs, lambda: None)
    page.url_edit.setText(f.url + "/")
    page.connect_now()
    import time

    end = time.time() + 10
    while time.time() < end and page.status.connection != searxng_check.OK:
        app.processEvents()
        time.sleep(0.02)
    assert page.status.connection == searxng_check.OK and prefs.searxng_url == f.url and page.use_box.isEnabled()


def test_preferences_has_the_advanced_button_and_hint(app):
    from wrf import ui_prefs

    d = ui_prefs.PreferencesDialog(settings.Settings(), lambda: None)
    assert d.advanced_button.text() == "Advanced..."
    assert any(lbl.text() == ui_advanced.HINT for lbl in d.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
