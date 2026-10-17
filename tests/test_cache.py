"""Cache clean-up: unused pictures go, used ones stay for 7 days, rejected ones are remembered in a small index, output folders are never touched."""

import os
import time

from wrf import cache, download
from wrf.models import Candidate, ImageRecord


def _file(d, name, age_days=0.0, size=10):
    p = d / name
    p.write_bytes(b"x" * size)
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return p


def _rec(path):
    r = ImageRecord(candidate=Candidate("https://a/x.jpg", None, "a", None, None, "x"), path=path)
    return r


def test_unused_pictures_are_deleted_and_used_ones_stay(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    used, unused, extra = _file(images, "used.jpg"), _file(images, "unused.jpg"), _file(images, "extra.jpg")
    out = cache.finish_run(images, {"side": [_rec(used)]}, {"side": [_rec(extra)]}, {})
    assert used.exists() and extra.exists() and not unused.exists()
    assert out["removed"] == 1 and out["kept"] == 2


def test_used_copies_are_deleted_after_seven_days_without_use(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    old, fresh = _file(images, "old.jpg", age_days=8), _file(images, "fresh.jpg", age_days=3)
    old_used = _file(images, "old_used.jpg", age_days=30)
    cache.finish_run(images, {"side": [_rec(old_used)]}, {}, {})  # used in THIS run: its "last used" is now
    assert old_used.exists() and not old.exists() and not fresh.exists()  # fresh.jpg was unused in this run, so it is gone as well
    later = time.time() + 8 * 86400
    cache.finish_run(images, {}, {}, {}, now=later)
    assert not old_used.exists()  # 8 days later nothing used it


def test_rejected_pictures_are_remembered_and_skipped_next_time_unless_the_filter_is_off(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    gone = Candidate("https://a.example/tiny.jpg", None, "a.example", None, None, "x")
    blurry = Candidate("https://a.example/blur.jpg", None, "a.example", None, None, "x")
    fresh = Candidate("https://a.example/new.jpg", None, "a.example", None, None, "x")
    cache.finish_run(images, {}, {}, {download.cache_key(gone.image_url): "small", download.cache_key(blurry.image_url): "blurry"})
    assert (images / "rejected.json").is_file()
    kept, skipped = cache.skip_known([gone, blurry, fresh], images, frozenset())
    assert kept == [fresh] and skipped == 2
    kept, skipped = cache.skip_known([gone, blurry, fresh], images, frozenset({"blurry"}))  # the user allows blurry pictures
    assert kept == [blurry, fresh] and skipped == 1
    assert cache.skip_known([gone], tmp_path / "nothing", frozenset()) == ([gone], 0)


def test_the_index_file_itself_and_old_entries(tmp_path):
    images = tmp_path / "images"
    images.mkdir()
    now = time.time()
    cache.finish_run(images, {}, {}, {"k1": "small"}, now=now - 100 * 86400)  # recorded long ago
    cache.finish_run(images, {}, {}, {"k2": "broken"}, now=now)
    index = cache.load_index(images)
    assert "k2" in index and "k1" not in index  # entries older than 90 days are forgotten
    assert (images / "rejected.json").exists()


def test_downloaded_videos_are_deleted_but_output_folders_are_never_touched(tmp_path):
    images = tmp_path / "cache" / "images"
    images.mkdir(parents=True)
    videos = tmp_path / "cache" / "video" / "videos"
    videos.mkdir(parents=True)
    (videos / "v.mp4").write_bytes(b"x" * 100)
    output = tmp_path / "output" / "glock-17"
    output.mkdir(parents=True)
    keep = _file(output, "01_a.jpg")
    cache.finish_run(images, {}, {}, {})
    assert not videos.exists() and keep.exists()
    assert cache.size_mb(tmp_path / "cache") >= 0 and cache.size_mb(tmp_path / "missing") == 0
