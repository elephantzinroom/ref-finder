import pytest


@pytest.fixture(autouse=True)
def _no_real_saved_pages(tmp_path_factory, monkeypatch):
    """Tests never read the developer's own saved_pages/ folder."""
    from wrf import config

    monkeypatch.setattr(config, "SAVED_PAGES_DIR", tmp_path_factory.mktemp("no_saved_pages"))
