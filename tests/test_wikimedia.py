"""(0.28, items 7, 12) Wikimedia: thumbnails only, one 429 honoured, then left alone for hours, remembered across runs."""

import httpx
import pytest

from wrf import config, download, runctl, wikimedia


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    yield tmp_path


def test_originals_become_thumbnails_of_a_listed_width():
    url = "https://upload.wikimedia.org/wikipedia/commons/a/ab/FAMAS_F1.jpg"
    assert wikimedia.thumbnail(url) == "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/FAMAS_F1.jpg/1920px-FAMAS_F1.jpg"
    assert wikimedia.thumbnail("https://upload.wikimedia.org/wikipedia/commons/a/ab/Plan.svg").endswith("Plan.svg")  # an SVG is not rewritten
    assert wikimedia.thumbnail("https://example.com/a/ab/x.jpg") == "https://example.com/a/ab/x.jpg"
    from wrf import fullsize

    assert "/thumb/" in fullsize.upgrade_url(url)


def test_a_429_leaves_wikimedia_alone_for_hours_in_every_run(state):
    assert wikimedia.allowed()
    wikimedia.note_429(0.0, now=1000.0)
    assert not wikimedia.allowed(now=1000.0 + 3600) and wikimedia.allowed(now=1000.0 + wikimedia.BACKOFF_HOURS * 3600 + 1)
    assert (state / "wikimedia_state.json").is_file()


def test_the_hourly_budget_is_counted_across_runs():
    now = 5000.0
    for i in range(wikimedia.HOUR_CAP):
        wikimedia.count_request(now + i)
    assert not wikimedia.allowed(now + wikimedia.HOUR_CAP)
    assert wikimedia.allowed(now + 4000)  # an hour later the count has run out


def test_download_stops_asking_wikimedia_after_the_first_429_and_does_not_fail_the_rest(tmp_path):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(429, headers={"retry-after": "120"})

    from wrf.models import Candidate

    cands = [Candidate(f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/F{i}.jpg/1920px-F{i}.jpg", None, "upload.wikimedia.org", None, None, "t") for i in range(6)]
    runctl.arm(600)
    with runctl.running(lambda m: None, 600) as ctl:
        results = download.fetch_all(cands, tmp_path / "img", delay=0.0, transport=httpx.MockTransport(handler))
        assert ctl.wikimedia_slowed
    assert len(calls) == 1  # one request, then Wikimedia was left alone
    assert sum(1 for r in results if "wikimedia asked" in (r.error or "")) == 5
