"""failed_downloads.txt: reasons in plain words, grouping, BOM, recovered pictures left out, and only attempted pictures listed."""

from pathlib import Path

from wrf import failures
from wrf.download import FetchResult
from wrf.models import Candidate, ImageRecord


def _c(url, domain, page=None, title="", **kw):
    return Candidate(url, page, domain, None, None, "x", title=title, **kw)


def test_reasons_are_plain_words():
    assert "blocked the program" in failures.reason("HTTPStatusError: Client error '403 Forbidden' for url")
    assert "blocked the program" in failures.reason("HTTPStatusError: 429 Too Many Requests")
    assert "dead link" in failures.reason("HTTPStatusError: Client error '404 Not Found'")
    assert "dead link" in failures.reason("ConnectError: [Errno 11001] getaddrinfo failed")
    assert "timed out" in failures.reason("ReadTimeout: ")
    assert "too big" in failures.reason("ValueError: file too large")
    assert "web page instead" in failures.reason("ValueError: not an image (text/html; charset=utf-8)")
    assert "long wait" in failures.reason("ValueError: skipped: the site asks for a long Crawl-delay (only the Deeper search waits)")
    assert failures.reason("Weird: thing").startswith("could not be downloaded")


def test_the_list_is_grouped_by_site_with_the_most_failures_first_and_has_a_bom(tmp_path):
    results = [FetchResult(_c(f"https://a.example/{i}.jpg", "a.example", f"https://a.example/p{i}", "field strip photo"), error="ReadTimeout: ")
               for i in range(2)]
    results += [FetchResult(_c(f"https://бета.example/{i}.jpg", "бета.example", None), error="HTTPStatusError: 403") for i in range(3)]
    results.append(FetchResult(_c("https://ok.example/1.jpg", "ok.example"), path=Path("x.jpg")))
    failed = failures.from_results(results)
    assert len(failed) == 5  # the successful download is not a failure
    path = failures.write(failed, tmp_path)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM: Notepad shows Cyrillic correctly
    text = raw.decode("utf-8-sig")
    assert text.index("бета.example") < text.index("a.example")  # most failures first
    assert "(3 pictures)" in text and "(2 pictures)" in text and "the site blocked the program" in text and "timed out" in text
    assert "likely section: disassembled" in text and "(no page address)" in text


def test_a_picture_found_through_a_copy_is_not_listed():
    gone = _c("https://dead.example/x.jpg", "dead.example")
    still = _c("https://other.example/y.jpg", "other.example")
    failed = failures.from_results([FetchResult(gone, error="404"), FetchResult(still, error="404")])
    copy = ImageRecord(candidate=_c("https://web.archive.org/web/2id_/https://dead.example/x.jpg", "dead.example",
                                    original_url="https://dead.example/x.jpg", via="archive"), path=Path("c.jpg"))
    left = failures.drop_recovered(failed, [copy])
    assert [f.candidate.domain for f in left] == ["other.example"]


def test_an_empty_run_still_writes_the_file(tmp_path):
    path = failures.write([], tmp_path)
    assert path.name == "failed_downloads.txt" and "No pictures failed" in path.read_text(encoding="utf-8-sig")


def test_section_guess_reads_title_query_and_addresses():
    assert failures.guess_section(_c("https://a/x.jpg", "a", title="Rusty bolt close up")) == "closeups"
    assert failures.guess_section(_c("https://a/x.jpg", "a", None, "", query="AK-74 field strip")) == "disassembled"
    assert failures.guess_section(_c("https://a/x.jpg", "a", title="a photo")) == "unknown"
