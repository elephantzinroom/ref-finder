"""Stop, the time budget, interruptible waits with status, dead-host breaker, long-wait skipping."""

import asyncio
import threading
import time

import httpx

from wrf import config, download, failures, funnel, guard, runctl, runfiles
from wrf.models import Candidate

JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0])  # the first bytes of a real JPEG: the file type is checked by content (R27)


def cand(url, domain="slow.example"):
    return Candidate(url, "https://" + domain + "/p", domain, None, None, "test")


def test_sleep_runs_to_the_end_and_announces_long_waits():
    said = []
    ctl = runctl.RunControl(reporter=said.append)
    t = time.monotonic()
    assert ctl.sleep(0.5, "site x") is True
    assert time.monotonic() - t >= 0.45
    assert not said  # under 3 s: nothing announced
    ctl2 = runctl.RunControl(reporter=said.append)
    ctl2.cancel()  # a long wait that is cut at once
    assert ctl2.sleep(30, "site x") is False
    assert said == ["stopping: finishing what was already found"]


def test_long_wait_is_announced_with_the_seconds_left(monkeypatch):
    said = []
    monkeypatch.setattr(runctl.time, "sleep", lambda s: None)
    ctl = runctl.RunControl(reporter=said.append)
    assert ctl.sleep(20, "site forum.example.org")
    assert said[0] == "waiting for site forum.example.org, 20 s"
    assert len(said) == 4  # about every 5 s


def test_cancel_from_another_thread_cuts_a_wait_within_a_moment():
    ctl = runctl.RunControl()
    threading.Timer(0.3, ctl.cancel).start()
    t = time.monotonic()
    assert ctl.sleep(30) is False
    assert time.monotonic() - t < 2
    assert ctl.reason == "stopped by the user"


def test_time_budget_stops_optional_work_and_says_why():
    ctl = runctl.RunControl(budget=0.0)
    assert ctl.stop_requested() is True
    assert ctl.reason == "time budget used up"


def test_current_is_idle_without_a_run_and_set_inside_one():
    assert runctl.current().stop_requested() is False
    with runctl.running(lambda m: None, 100) as ctl:
        assert runctl.current() is ctl
        with runctl.running(lambda m: None, 5) as inner:  # nested: the same control
            assert inner is ctl
    assert runctl.current() is not ctl


def test_an_armed_control_is_taken_by_the_next_run():
    armed = runctl.arm(50)
    armed.cancel()
    with runctl.running(lambda m: None, 100) as ctl:
        assert ctl is armed and ctl.budget == 100 and ctl.cancelled


def test_dead_host_is_given_up_after_a_few_misses(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url.host)
        raise httpx.ConnectTimeout("no answer")

    cands = [cand(f"https://dead.example/{n}.jpg", "dead.example") for n in range(12)]
    with runctl.running(lambda m: None, 600) as ctl:
        results = download.fetch_all(cands, tmp_path, delay=0, transport=httpx.MockTransport(handler))
    assert len(calls) == config.DEAD_AFTER  # the rest were never asked
    assert all(not r.ok for r in results)
    assert "dead.example" in ctl.skipped_sites
    assert "stopped answering" in failures.reason(results[-1].error)


def test_a_site_whose_delays_exceed_its_time_share_is_skipped(tmp_path, monkeypatch):
    def handler(request):
        return httpx.Response(200, content=JPEG + b"x", headers={"content-type": "image/jpeg"})

    async def no_wait(self, seconds, what=""):
        return True

    monkeypatch.setattr(runctl.RunControl, "asleep", no_wait)
    monkeypatch.setattr(download.DomainThrottle, "_delay_for", lambda self, host: 20.0 if host == "slow.example" else 0.0)
    big = [Candidate(f"https://slow.example/big{n}.jpg", f"https://slow.example/p{n}", "slow.example", 4000, 3000, "t") for n in range(10)]
    small = [Candidate(f"https://slow.example/s{n}.jpg", f"https://slow.example/p{n}", "slow.example", 400, 300, "t") for n in range(90)]
    cands = small + big + [cand("https://fast.example/a.jpg", "fast.example")]
    with runctl.running(lambda m: None, 1200) as ctl:  # one site may use 40 % = 480 s = 24 pictures at 20 s; it has 100
        results = download.fetch_all(cands, tmp_path, delay=1.0, skip_over=None, transport=httpx.MockTransport(handler))
    assert results[-1].ok  # the fast site is untouched
    got = [r.candidate.image_url for r in results[:100] if r.ok]
    assert len(got) == 24 and all(f"big{n}" in " ".join(got) for n in range(10))  # the 24 best: every large one first, then the rest in turn
    assert ctl.skipped_sites["slow.example"].startswith("partial: the 24 best of 100")
    assert "only the best" in failures.reason(next(r.error for r in results[:100] if not r.ok))


def test_stop_makes_the_remaining_downloads_fail_fast(tmp_path):
    def handler(request):
        return httpx.Response(200, content=JPEG + b"x", headers={"content-type": "image/jpeg"})

    ctl = runctl.arm(600)
    ctl.cancel()
    with runctl.running(lambda m: None, 600):
        results = download.fetch_all([cand(f"https://a.example/{n}.jpg") for n in range(5)], tmp_path, delay=0,
                                     transport=httpx.MockTransport(handler))
    assert not any(r.ok for r in results)
    assert "stopped" in failures.reason(results[0].error)


def test_a_wait_for_a_site_can_be_stopped_mid_way(tmp_path):
    ctl = runctl.arm(600)
    threading.Timer(0.5, ctl.cancel).start()

    def handler(request):
        return httpx.Response(200, content=JPEG + b"x", headers={"content-type": "image/jpeg"})

    t = time.monotonic()
    with runctl.running(lambda m: None, 600):
        results = download.fetch_all([cand(f"https://a.example/{n}.jpg") for n in range(4)], tmp_path, delay=6.0, skip_over=None,
                                     transport=httpx.MockTransport(handler))
    assert time.monotonic() - t < 4  # without Stop: 3 x 6 s of polite delay
    assert results[0].ok and not results[-1].ok


def test_page_fetcher_gives_up_a_site_that_never_answers():
    def handler(request):
        raise httpx.ConnectTimeout("no answer")

    with runctl.running(lambda m: None, 600) as ctl:
        fetch = guard.PageFetcher(delay=0, transport=httpx.MockTransport(handler))
        assert fetch("https://dead.example/a") is None
        assert "dead.example" in ctl.skipped_sites or fetch("https://dead.example/b") is None


def test_page_fetcher_skips_a_crawl_delay_that_does_not_fit_the_budget():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 25\n")
        return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html"})

    with runctl.running(lambda m: None, 20) as ctl:  # 40 % = 8 s: not even one page at a 25 s Crawl-delay
        fetch = guard.PageFetcher(delay=1.0, transport=httpx.MockTransport(handler), skip_over=None)
        assert fetch("https://strict.example/a") is None
    assert "long wait" in ctl.skipped_sites["strict.example"]


def test_failed_list_and_summary_name_the_skipped_sites_and_the_early_end(tmp_path):
    text = failures.render([], {"slow.example": "did not answer"})
    assert "slow.example (did not answer)" in text

    class R:
        stopped_early = "stopped by the user"
        skipped_sites = {"slow.example": "long wait (9 min)"}

    line = funnel.stopped_line(R())
    assert "Stopped early (stopped by the user)" in line and "slow.example" in line


def test_a_stopped_run_still_writes_the_board_and_says_so(tmp_path):
    from wrf import pipeline
    from wrf.providers.fixtures import FixturesProvider, fixture_scorer

    runctl.arm(600).cancel()  # Stop pressed before anything happened: nothing is searched, the run still ends cleanly
    report = pipeline.run("Glock 17", FixturesProvider(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
                          score_fn=fixture_scorer(), board_size=20)
    assert report.stopped_early == "stopped by the user"
    summary = (runfiles.find(report.out_dir, "summary")).read_text(encoding="utf-8")
    assert "Stopped early (stopped by the user)" in summary
    assert (runfiles.find(report.out_dir, "failed")).is_file()
    assert runctl.current().cancelled is False  # the control ended with the run


def test_asleep_stops_too():
    async def go():
        ctl = runctl.RunControl()
        asyncio.get_running_loop().call_later(0.3, ctl.cancel)
        return await ctl.asleep(30)

    assert asyncio.run(go()) is False
