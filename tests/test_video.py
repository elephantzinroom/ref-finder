import csv
import shutil
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest

from wrf import config, video, video_youtube, runfiles
from wrf.models import Candidate
from wrf.providers.searxng import SearXNGProvider, VideoHit

pytest.importorskip("scenedetect")

URL = "https://www.youtube.com/watch?v=abc123"


def make_video(path: Path, scenes=3, seconds=2, fps=10, size=(1280, 720)) -> Path:
    """A synthetic clip: each scene is a different sharp noise pattern held for `seconds`."""
    w, h = size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    rng = np.random.default_rng(7)
    for _ in range(scenes):
        base = rng.integers(0, 255, (h // 40, w // 40, 3), dtype=np.uint8)
        frame = cv2.resize(base, size, interpolation=cv2.INTER_NEAREST)
        for _ in range(seconds * fps):
            writer.write(frame)
    writer.release()
    return path


@pytest.fixture(scope="module")
def clip(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("vid") / "clip.mp4")


# ---- pure helpers -------------------------------------------------------------------

def test_with_timestamp():
    assert video.with_timestamp("https://www.youtube.com/watch?v=x", 83.7) == "https://www.youtube.com/watch?v=x&t=83s"
    assert video.with_timestamp("https://youtu.be/x", 5) == "https://youtu.be/x?t=5s"
    assert video.with_timestamp("https://vimeo.com/1", 5) == "https://vimeo.com/1"


def test_sample_times_short_scenes_get_three_long_scenes_get_more():
    short = video.sample_times([(10.0, 14.0)])[0]
    assert len(short) == 3 and 10.0 < short[0] < short[1] < short[2] < 14.0
    long_ = video.sample_times([(0.0, 150.0)])[0]
    assert len(long_) == video.SAMPLES_MAX == 24  # a 150 s shot is not judged from 3 frames
    mid = video.sample_times([(0.0, 30.0)])[0]
    assert len(mid) == 5  # one per ~6 s
    assert all(0.0 < t < 30.0 for t in mid) and mid == sorted(mid)


def test_sample_times_thinning_and_empty():
    many = [(float(i), i + 1.0) for i in range(100)]
    thinned = video.sample_times(many, max_scenes=10)
    assert len(thinned) == 10
    assert thinned[0][1] < 1.0 and thinned[-1][1] > 90  # spread over the whole video
    assert video.sample_times([]) == []
    assert video.scene_samples(5.0, 5.0) == [5.0, 5.0, 5.0]  # zero-length scene still safe


def test_picks_per_scene_scale_with_length():
    assert [video.picks_for_scene(s) for s in (0.5, 3, 20, 60, 150, 900)] == [1, 1, 1, 3, 6, 6]


def test_pick_frames_respects_limit_gap_and_quality():
    t = [10.0, 11.0, 20.0, 30.0, 31.0]
    blur = [500, 500, 500, 50, 500]
    fill = [0.9, 0.95, 0.8, 0.99, 0.7]
    # frame 3 is blurry; 0 and 1 are 1 s apart so only the better (1) is taken
    assert video.pick_frames(t, blur, fill, limit=3, min_gap=5.0) == [1, 2, 4]
    assert video.pick_frames(t, blur, fill, limit=1) == [1]
    assert video.pick_frames(t, blur, fill, limit=5, min_gap=0.0) == [0, 1, 2, 4]
    assert video.pick_frames([], [], [], limit=3) == []


def test_pick_frame_needs_sharp_and_filled_then_best_fill():
    t = [1.0, 2.0, 3.0]
    assert video.pick_frame(t, blur=[500, 600, 700], fill=[0.6, 0.9, 0.7]) == 1
    assert video.pick_frame(t, blur=[500, 50, 700], fill=[0.6, 0.9, 0.7]) == 2  # blurry one skipped
    assert video.pick_frame(t, blur=[500, 600, 700], fill=[0.2, 0.3, 0.4]) is None  # gun too small
    assert video.pick_frame(t, blur=[50, 60, 70], fill=[0.9, 0.9, 0.9]) is None  # all blurry
    assert video.pick_frame(t[:2], blur=[500, 900], fill=[0.8, 0.8]) == 1  # tie -> sharper


# ---- scenes and frames from a real (synthetic) video ------------------------------

def test_find_scenes_splits_the_cuts(clip):
    scenes = video.find_scenes(clip)
    assert len(scenes) == 3
    assert scenes[0][0] == pytest.approx(0.0, abs=0.01)
    assert scenes[1][0] == pytest.approx(2.0, abs=0.15)
    assert scenes[2][1] == pytest.approx(6.0, abs=0.15)


def test_single_shot_video_is_one_scene(tmp_path):
    one = make_video(tmp_path / "one.mp4", scenes=1, seconds=3)
    scenes = video.find_scenes(one)
    assert len(scenes) == 1 and scenes[0][1] == pytest.approx(3.0, abs=0.2)


@pytest.mark.parametrize("use_ffmpeg", [True, False])
def test_extract_frame_with_and_without_ffmpeg(clip, tmp_path, monkeypatch, use_ffmpeg):
    if use_ffmpeg and not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    if not use_ffmpeg:
        monkeypatch.setattr(video.shutil, "which", lambda name: None)
    dest = tmp_path / "f" / "frame.jpg"
    assert video.extract_frame(clip, 3.0, dest)
    img = cv2.imread(str(dest))
    assert img is not None and img.shape[:2] == (720, 1280)
    assert not video.extract_frame(clip.with_name("missing.mp4"), 1.0, tmp_path / "x.jpg")


def test_long_single_shot_yields_several_frames(tmp_path):
    long_clip = make_video(tmp_path / "long.mp4", scenes=1, seconds=60, fps=2, size=(1280, 720))
    cands = video.frames_from_video(long_clip, URL, tmp_path / "fr", fill_fn=lambda p: [0.9] * len(p))
    assert 2 <= len(cands) <= video.PICKS_MAX
    times = sorted(c.timestamp for c in cands)
    assert all(b - a >= video.MIN_GAP for a, b in zip(times, times[1:]))  # not the same moment


def test_frames_from_video_keeps_one_good_frame_per_scene(clip, tmp_path):
    calls = []

    def fill(paths):
        calls.append(len(paths))
        # frames are named <stem>_<ms>.jpg; call order is scene 1, 2, 3 (3 frames each)
        scene = len(calls)
        return [0.9 if scene != 2 else 0.1] * len(paths)  # gun too small in scene 2

    cands = video.frames_from_video(clip, URL, tmp_path / "frames", fill_fn=fill)
    assert calls == [3, 3, 3]
    assert len(cands) == 2
    for c in cands:
        assert c.source == "video" and c.page_url == URL and c.domain == "youtube.com"
        assert c.image_url.startswith("file:///") and Path(c.image_url.split("file:///")[1]).is_file()
        assert c.timestamp is not None and c.width is None
    assert cands[0].timestamp < 2.0 and cands[1].timestamp > 4.0  # scenes 1 and 3


def test_blurry_frames_are_never_picked(tmp_path):
    flat = tmp_path / "flat.mp4"
    writer = cv2.VideoWriter(str(flat), cv2.VideoWriter_fourcc(*"mp4v"), 10, (1280, 720))
    for _ in range(30):
        writer.write(np.full((720, 1280, 3), 120, dtype=np.uint8))
    writer.release()
    assert video.frames_from_video(flat, URL, tmp_path / "fr", fill_fn=lambda p: [0.99] * len(p)) == []


# ---- download + orchestration -----------------------------------------------------

class FakeYDL:
    duration = 120
    made = []

    def __init__(self, opts):
        self.opts = opts
        FakeYDL.made.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        if download:
            Path(self.opts["outtmpl"].replace("%(id)s.%(ext)s", "abc.mp4")).write_bytes(b"x")
        return {"id": "abc", "ext": "mp4", "duration": FakeYDL.duration}

    def prepare_filename(self, info):
        return self.opts["outtmpl"].replace("%(id)s", info["id"]).replace("%(ext)s", info["ext"])


def test_download_video_options_and_duration_limit(tmp_path):
    FakeYDL.duration = 120
    path = video_youtube.download_video(URL, tmp_path, ydl_factory=FakeYDL)
    assert path == tmp_path / "abc.mp4" and path.is_file()
    opts = FakeYDL.made[-1]
    assert opts["format"] == "bestvideo/best" and opts["noplaylist"] is True
    assert opts["max_filesize"] == config.VIDEO_MAX_BYTES
    FakeYDL.duration = config.VIDEO_MAX_SECONDS + 1
    with pytest.raises(ValueError, match="too long"):
        video_youtube.download_video(URL, tmp_path, ydl_factory=FakeYDL)


class FakeSearch:
    def __init__(self, hits):
        self.hits = hits
        self.queries = []

    def search_videos(self, query, limit=10, engines=None):
        self.queries.append(query)
        return self.hits


def test_collect_survives_a_bad_video_and_respects_the_cap(clip, tmp_path):
    hits = [VideoHit(f"https://www.youtube.com/watch?v={i}", f"video {i}", "youtube") for i in range(5)]
    seen = []

    def downloader(url, out_dir):
        seen.append(url)
        if url.endswith("=1"):
            raise RuntimeError("HTTP Error 403: Forbidden")
        return clip

    searcher = FakeSearch(hits)
    result = video_youtube.collect(
        "Glock 17", searcher, tmp_path, fill_fn=lambda p: [0.9] * len(p), downloader=downloader,
        max_videos=3,
    )
    assert searcher.queries[:2] == ["Glock 17 C&Rsenal", "Glock 17 Forgotten Weapons"]  # preferred channels first
    assert searcher.queries[2:5] == ["Glock 17", "Glock 17 review", "Glock 17 close up"]
    assert searcher.queries[5:] == ["Glock 17 disassembly Brownells", "Glock 17 disassembly Garand Thumb"]
    assert result.found == 5 and seen == [h.url for h in hits[:3]]
    assert result.downloaded == 2 and len(result.errors) == 1 and "403" in result.errors[0]
    assert result.frames == len(result.candidates) == 6  # 3 scenes x 2 good videos


def test_search_videos_parses_watch_pages():
    def handler(req):
        assert req.url.params["categories"] == "videos" and req.url.params["format"] == "json"
        return httpx.Response(200, json={"results": [
            {"url": URL, "title": "AR-15 field strip", "engine": "youtube"},
            {"url": URL, "title": "duplicate", "engine": "bing videos"},
            {"url": "javascript:alert(1)", "title": "bad"},
            {"title": "no url"},
            {"url": "https://vimeo.com/55", "title": "Vimeo one", "engine": "vimeo"},
        ], "unresponsive_engines": [["google videos", "CAPTCHA"]]})

    p = SearXNGProvider("http://searx.test", transport=httpx.MockTransport(handler))
    hits = p.search_videos("ar15", limit=5, engines="youtube")
    assert [h.url for h in hits] == [URL, "https://vimeo.com/55"]
    assert hits[0].title == "AR-15 field strip" and hits[0].engine == "youtube"


# ---- pipeline + CSV ----------------------------------------------------------------

def test_frames_flow_through_the_pipeline_with_video_url_and_timestamp(clip, tmp_path):
    from wrf import pipeline
    from wrf.config import SiteList

    cands = video.frames_from_video(clip, URL, tmp_path / "fr", fill_fn=lambda p: [0.9] * len(p))

    class Nothing:
        name = "nothing"

        def search(self, query, site=None, limit=50):
            return []

    def score(recs, gun):
        for r in recs:
            r.scores.right_gun = 0.9
            r.scores.angle = {"three_quarter": 0.8}
        return recs

    report = pipeline.run(
        "Glock 17", Nothing(), sites=SiteList(), cache_dir=tmp_path / "c", output_root=tmp_path / "o",
        score_fn=score, extra_candidates=cands,
    )
    assert report.extra == len(cands) == 3 and report.placed >= 1
    with open(runfiles.find(tmp_path / "o" / "glock-17", "sources"), newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and all(r["video_url"] == URL and float(r["timestamp"]) >= 0 for r in rows)
    assert all(r["domain"] == "youtube.com" for r in rows)


def test_cli_youtube_source_needs_video_search_and_extras(monkeypatch, capsys):
    from wrf import __main__ as cli

    assert cli.main(["Glock 17", "--provider", "fixtures", "--video-source", "youtube"]) == 1
    assert "video search" in capsys.readouterr().err
    monkeypatch.setattr(video_youtube, "check_extras", lambda: 'video extras missing (yt-dlp); run: pip install -e ".[video]"')
    monkeypatch.setattr(cli, "make_provider", lambda name: (SearXNGProvider("http://x.test"), None))
    assert cli.main(["Glock 17", "--video-source", "youtube"]) == 1
    assert "pip install" in capsys.readouterr().err


def test_non_video_rows_have_empty_video_columns(tmp_path):
    from wrf import export
    from wrf.models import ImageRecord, Placement

    src = tmp_path / "a.jpg"
    src.write_bytes(b"x")
    rec = ImageRecord(candidate=Candidate("u", "http://p", "d", None, None, "t"), path=src)
    rec.placement = Placement("side", 1, 0.5)
    rows = export.export_folders({"side": [rec]}, tmp_path / "out")
    assert rows[0]["video_url"] == "" and rows[0]["timestamp"] == ""


def test_preferred_channels_come_first_by_author_or_title():
    from wrf.providers.searxng import VideoHit

    chans = {"history": ["C&Rsenal", "Forgotten Weapons"], "disassembly": ["Brownells", "Garand Thumb"]}
    a = VideoHit("u1", "random review", "yt")
    b = VideoHit("u2", "Beretta 92 field strip", "yt", author="Garand Thumb")
    c = VideoHit("u3", "Primer: Carcano - C&Rsenal", "yt")
    d = VideoHit("u4", "Mosin", "yt", author="Forgotten Weapons")
    assert [h.url for h in video_youtube.prefer_channels([a, b, c, d], chans)] == ["u3", "u4", "u2", "u1"]
    assert video_youtube.preferred_channels()["history"] == ["C&Rsenal", "Forgotten Weapons"]
    assert "Brownells" in video_youtube.preferred_channels()["disassembly"]


def test_fixed_windows_cover_a_long_clip_back_to_back():
    w = video.fixed_windows(100.0)
    assert w[0][0] == 0.0 and w[-1][1] == 100.0 and all(a[1] == b[0] for a, b in zip(w, w[1:]))
    assert all(e - s >= video.SEGMENT_SECONDS / 3 for s, e in w) and video.fixed_windows(0) == []
    assert video.fixed_windows(10.0) == [(0.0, 10.0)] and video.fixed_windows(31.0) == [(0.0, 15.0), (15.0, 31.0)]


def test_a_long_video_gets_fixed_windows_without_scene_detection(monkeypatch, tmp_path):
    monkeypatch.setattr(video, "clip_seconds", lambda p: 1080.0)
    assert video.find_scenes(tmp_path / "x.mp4") == video.fixed_windows(1080.0)


def test_cli_survives_a_console_that_cannot_print_the_title(monkeypatch, capsys):
    import io
    import sys

    from wrf import __main__ as cli

    narrow = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", narrow)
    monkeypatch.setattr(sys, "stderr", narrow)
    assert cli.main(["Glock 17", "--provider", "fixtures", "--video-source", "youtube"]) == 1  # prints the plain error, does not crash
    print("\u0410\u041a-74 \u0444\u043e\u0442\u043e")  # would raise UnicodeEncodeError before the fix
