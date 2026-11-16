from pathlib import Path

import os

import pytest

os.environ.setdefault("WRF_IN_PROCESS", "1")  # pictures are checked in the test process, not in worker processes (imagesafe.py has its own tests of the pool)
os.environ.setdefault("WRF_FLAGS", "-commons_categories,-met_api")  # the keyless API sources are on in the program, but no test asks Wikimedia or the Met (tests of them switch their flag on)
os.environ.setdefault("WRF_NO_OPEN", "1")  # no test ever opens a board in PureRef (0.21.2: they left dozens of windows open)
os.environ.setdefault("WRF_NO_PACING", "1")  # no test ever waits for, or writes, the real search counter (pacing.py has its own tests)


@pytest.fixture(autouse=True)
def _no_real_saved_pages(tmp_path_factory, monkeypatch):
    """Tests never read the developer's own saved_pages/ folder."""
    from wrf import config

    monkeypatch.setattr(config, "SAVED_PAGES_DIR", tmp_path_factory.mktemp("no_saved_pages"))


@pytest.fixture(autouse=True)
def _no_real_settings(tmp_path_factory, monkeypatch):
    """Tests never read or write the developer's own settings.json. (2026-11-13: with a custom output folder chosen in Preferences, the tests that run the command line
    wrote their made-up boards into that folder and one of them failed.) A test that needs a settings file sets its own path."""
    from wrf import config

    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path_factory.mktemp("no_settings") / "settings.json")


@pytest.fixture(autouse=True)
def _no_real_update_file(monkeypatch):
    """Tests never ask the real update file (the GitHub Gist, set in config.VERSION_URL on 2026-11-14): its address is a placeholder here, which the
    update check knows as "not set up" and never asks. A test that needs an answer sets WRF_VERSION_URL to its own server on this PC."""
    from wrf import config

    monkeypatch.setattr(config, "VERSION_URL", "https://example.invalid/weapon-reference-finder/version.json")


@pytest.fixture(autouse=True)
def _own_data_dir(tmp_path_factory, monkeypatch):
    """Tests take their instance lock in their own folder, so a program the developer has running never makes a test refuse to start."""
    from wrf import config

    monkeypatch.setattr(config, "DATA_DIR", tmp_path_factory.mktemp("data_dir"))


@pytest.fixture(autouse=True)
def _no_archive_index(tmp_path_factory, monkeypatch):
    """Runs in tests do not pick up galleries from the shipped Web Archive index (tests of that module opt in)."""
    from wrf import archive_index

    archive_index.load.cache_clear()
    monkeypatch.setattr(archive_index, "INDEX", tmp_path_factory.mktemp("no_index") / "none.json")
    yield
    archive_index.load.cache_clear()


@pytest.fixture(autouse=True)
def _qt_cleanup():
    """After every test: let running search threads finish and destroy every window NOW. A window kept alive by the traceback of a FAILED test
    (or by a thread still finishing) used to be destroyed at a random later moment and Qt then aborted the whole test run, hiding the real failure."""
    yield
    import sys

    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    from wrf import ui_worker

    for worker in list(ui_worker._RUNNING):
        worker.wait(120000)
    app.processEvents()
    for widget in app.topLevelWidgets():
        widget.hide()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


import pytest as _pytest  # noqa: E402


@_pytest.fixture(autouse=True)
def _default_folders():
    """Folders and layout are the defaults in every test (Preferences / --output state never leaks from one test to the next)."""
    from wrf import paths

    paths.reset()
    yield
    paths.reset()


@pytest.fixture(autouse=True)
def _no_extra_sites(tmp_path_factory, monkeypatch):
    """Runs in tests do not read the shipped extra sites (extra_sites.toml), the site name indexes (site_indexes.json) or the source sites by country
    (source_sites.toml): tests of those opt in with the `real_sources` fixture."""
    from wrf import extra_sites, site_index, source_sites, trusted

    empty = tmp_path_factory.mktemp("no_extra")
    caches = (extra_sites.load, site_index.load, source_sites.load, trusted.domains)
    for cache in caches:
        cache.cache_clear()
    monkeypatch.setattr(extra_sites, "DATA", empty / "none.toml")
    monkeypatch.setattr(site_index, "INDEX", empty / "none.json")
    monkeypatch.setattr(source_sites, "DATA_FILE", empty / "none_sources.toml")
    yield
    monkeypatch.undo()
    for cache in caches:
        cache.cache_clear()


@pytest.fixture
def real_sources(monkeypatch):
    """The shipped extra sites and name indexes, for the tests that check them."""
    from wrf import extra_sites, site_index, source_sites, trusted

    monkeypatch.setattr(extra_sites, "DATA", Path(extra_sites.__file__).parent / "data" / "extra_sites.toml")
    monkeypatch.setattr(site_index, "INDEX", Path(site_index.__file__).parent / "data" / "site_indexes.json")
    monkeypatch.setattr(source_sites, "DATA_FILE", Path(source_sites.__file__).parent / "data" / "source_sites.toml")
    for cache in (extra_sites.load, site_index.load, source_sites.load, trusted.domains):
        cache.cache_clear()


@pytest.fixture(autouse=True)
def _no_mirror_clip(monkeypatch, request):
    """(0.26, A10) The mirror test of the side direction reads CLIP twice; tests that fake the side scores must not start the real model (a test marked real_mirror may)."""
    if "real_mirror" in request.keywords:
        return
    from wrf import orientation

    monkeypatch.setattr(orientation, "mirror_scores", lambda paths, scores: list(scores))
