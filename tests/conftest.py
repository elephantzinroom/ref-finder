import pytest


@pytest.fixture(autouse=True)
def _no_real_saved_pages(tmp_path_factory, monkeypatch):
    """Tests never read the developer's own saved_pages/ folder."""
    from wrf import config

    monkeypatch.setattr(config, "SAVED_PAGES_DIR", tmp_path_factory.mktemp("no_saved_pages"))


@pytest.fixture(autouse=True)
def _no_archive_index(tmp_path_factory, monkeypatch):
    """Runs in tests do not pick up galleries from the shipped Web Archive index (tests of that module opt in)."""
    from wrf import archive_index

    archive_index.load.cache_clear()
    monkeypatch.setattr(archive_index, "INDEX", tmp_path_factory.mktemp("no_index") / "none.json")
    yield
    archive_index.load.cache_clear()
