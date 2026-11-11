"""(0.28, item 22) Stop at ANY stage still writes the board from what is ready, the debug files and the finish block - never a lost run."""

import pytest

from wrf import dedupe, download, pipeline, runctl, runfiles, stages
from wrf.providers.fixtures import FixturesProvider, fixture_scorer

HOOKS = [(download, "fetch_all"), (dedupe, "collapse"), (stages, "image_filters"), (stages, "consensus")]


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("module,name", HOOKS)
def test_stop_at_each_stage_still_writes_everything(tmp_path, monkeypatch, module, name, fails):
    original = getattr(module, name)

    def hooked(*a, **k):
        runctl.current().cancel("stopped by the user")
        if fails:  # the picture-check helpers are ended at Stop: the stage that was using them can raise
            raise RuntimeError("helper process ended")
        return original(*a, **k)

    monkeypatch.setattr(module, name, hooked)
    runctl.arm(600)
    report = pipeline.run("Glock 17", FixturesProvider(), cache_dir=tmp_path / "c", output_root=tmp_path / "o", score_fn=fixture_scorer(), board_size=20, debug=True)
    out = report.out_dir
    assert report.stopped_early == "stopped by the user"
    for kind in ("summary", "failed"):
        assert runfiles.find(out, kind).is_file()
    assert (out / f"{report.stem}_debug.csv").is_file() and (out / f"{report.stem}_debug-log.txt").is_file()
    assert report.pur_path is not None or report.placed == 0
