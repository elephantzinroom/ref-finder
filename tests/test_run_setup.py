"""Cleanup step B7: what the command line and the window both do before a run lives in run_setup.py. The options it builds are the ones each side built by hand before."""

from __future__ import annotations

import pytest

from wrf import pipeline_end, run_setup, settings, ui_text
from wrf.providers.combined import CombinedProvider


def window_options_before(prefs):
    """The window's options exactly as ui_worker.default_runner wrote them before B7."""
    return dict(board_size=prefs.board_size, allow=list(prefs.allow) + (['patents'] if prefs.patents in ('both', 'only') else []) + (['pdf_link'] if prefs.pdf == 'link' else []), deep=prefs.deep, debug=prefs.debug,
                patents_only=prefs.patents == "only")


@pytest.mark.parametrize("patents", ["both", "photos", "only"])
@pytest.mark.parametrize("pdf", ["save", "link"])
@pytest.mark.parametrize("allow", [[], ["stock", "blurry"]])
def test_window_options_are_what_the_window_built_before(patents, pdf, allow):
    prefs = settings.Settings(board_size=120, allow=list(allow), deep=True, debug=False, patents=patents, pdf=pdf)
    now = run_setup.run_options(prefs.board_size, prefs.allow, prefs.deep, prefs.debug, with_patents=prefs.patents in ("both", "only"), patents_only=prefs.patents == "only", pdf_link=prefs.pdf == "link")
    assert now == window_options_before(prefs) and list(now) == list(window_options_before(prefs))
    assert prefs.allow == allow  # the user's own list is never changed


@pytest.mark.parametrize("patents_only", [False, True])
@pytest.mark.parametrize("allow", [[], ["patents"], ["small"]])
def test_command_line_options_are_what_the_command_line_built_before(patents_only, allow):
    before_allow = list(allow)
    if patents_only and "patents" not in before_allow:
        before_allow.append("patents")
    before = dict(max_images=40, board_size=60, allow=before_allow, deep=False, debug=True, saved_pages=["p.html"], patents_only=patents_only)
    now = run_setup.run_options(60, allow, False, True, with_patents=patents_only, patents_only=patents_only, max_images=40, saved_pages=["p.html"])
    assert now == before
    assert "pdf_link" not in now["allow"]  # the command line has no "PDF link only" switch


def test_own_searxng_joins_only_the_built_in_search_and_only_when_switched_on():
    on, off = settings.Settings(searxng_on=True, searxng_url="http://localhost:1"), settings.Settings()
    plain = object()
    assert run_setup.with_own_searxng(plain, "builtin", off) is plain
    assert run_setup.with_own_searxng(plain, "fixtures", on) is plain and run_setup.with_own_searxng(plain, "searxng", on) is plain
    assert isinstance(run_setup.with_own_searxng(plain, "builtin", on), CombinedProvider)


def test_the_stage_table_is_one_table():
    assert ui_text._STAGES is run_setup.STAGES and ui_text.stage_percent is run_setup.stage_percent
    assert pipeline_end._percent_of("sorting") == run_setup.stage_percent("sorting") == 90
    assert run_setup.stage_percent("something else") is None


def test_unknown_provider_name_is_refused():
    with pytest.raises(ValueError):
        run_setup.make_provider("nothing")
