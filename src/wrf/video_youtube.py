"""DEVELOPER-ONLY YouTube video source: `wrf "<gun>" --video-source youtube`. Never part of the installer (packaging/wrf.spec leaves it out).

search videos (Yandex Video / SearXNG `videos` category) -> yt-dlp (video stream only) -> frames (video.py). YouTube's terms restrict downloading, so the
shipped app uses only archives that allow it (video_step.py, docs/DECISIONS.md V1). Needs yt-dlp (`pip install -e ".[video-youtube]"`).
"""

from __future__ import annotations

import importlib.util
import time
from collections.abc import Callable
from pathlib import Path

from wrf import config, runctl
from wrf.video import FillFn, VideoResult, clip_fill, frames_from_video


def _watch(deadline: float):
    """yt-dlp progress hook: ends the download when the run is stopped or this video takes longer than VIDEO_DEADLINE."""
    def hook(_status) -> None:
        if runctl.current().stop_requested():
            raise RuntimeError("stopped: the run was stopped")
        if time.monotonic() > deadline:
            raise TimeoutError("timed out: the video took too long")
    return hook


def download_video(url: str, out_dir: Path, ydl_factory: Callable | None = None) -> Path:
    """Download the best video stream (no audio needed). Raises on failure."""
    if ydl_factory is None:
        import yt_dlp

        ydl_factory = yt_dlp.YoutubeDL
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": "bestvideo/best",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
        "retries": 2,
        "max_filesize": config.VIDEO_MAX_BYTES,
        "progress_hooks": [_watch(time.monotonic() + config.VIDEO_DEADLINE)],
    }
    with ydl_factory(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        duration = info.get("duration") or 0
        if duration and duration > config.VIDEO_MAX_SECONDS:
            raise ValueError(f"video too long ({int(duration)} s)")
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info))
    if not path.is_file():
        raise FileNotFoundError("download finished but the file is missing")
    return path


def preferred_channels() -> dict[str, list[str]]:
    """regions.toml [video_channels]: history channels first, disassembly channels for field-strip videos."""
    from wrf.origin import load_regions

    data = load_regions().get("video_channels", {})
    return {"history": list(data.get("history", [])), "disassembly": list(data.get("disassembly", []))}


def prefer_channels(hits: list, channels: dict[str, list[str]]) -> list:
    """Videos from preferred channels first (history channels, then disassembly ones), order kept inside groups."""
    def rank(hit) -> int:
        who = f"{getattr(hit, 'author', '')} {hit.title}".casefold()
        for i, name in enumerate(channels["history"] + channels["disassembly"]):
            if name.casefold() in who:
                return i
        return len(channels["history"]) + len(channels["disassembly"])

    return sorted(hits, key=rank)  # sorted() is stable


def collect(
    gun: str,
    searcher,
    work_dir: Path,
    *,
    fill_fn: FillFn = clip_fill,
    downloader: Callable[[str, Path], Path] = download_video,
    max_videos: int = config.VIDEO_MAX_VIDEOS,
    progress: Callable[[str], None] = lambda msg: None,
) -> VideoResult:
    """Search, download and mine videos. `searcher.search_videos(query)` gives watch URLs.

    One bad video never stops the rest; reasons are collected in `result.errors`.
    """
    result = VideoResult()
    seen: set[str] = set()
    hits = []
    channels = preferred_channels()
    queries = [f"{gun} {name}" for name in channels["history"]] + [gun, f"{gun} review", f"{gun} close up"]
    queries += [f"{gun} disassembly {name}" for name in channels["disassembly"][:2]]
    for query in queries:
        if runctl.current().stop_requested():
            break
        for hit in searcher.search_videos(query):
            if hit.url not in seen:
                seen.add(hit.url)
                hits.append(hit)
    hits = prefer_channels(hits, channels)
    result.found = len(hits)
    for hit in hits[:max_videos]:
        if runctl.current().stop_requested():
            break
        progress(f"downloading video: {hit.title[:50] or hit.url}")
        try:
            path = downloader(hit.url, work_dir / "videos")
            result.downloaded += 1
            progress("picking frames")
            frames = frames_from_video(path, hit.url, work_dir / "frames", fill_fn)
        except Exception as exc:
            result.errors.append(f"{hit.url}: {type(exc).__name__}: {exc}"[:200])
            continue
        result.candidates += frames
        result.frames += len(frames)
    return result



def check_extras() -> str | None:
    """None if yt-dlp and PySceneDetect are installed, else a plain instruction."""
    missing = [name for mod, name in (("yt_dlp", "yt-dlp"), ("scenedetect", "scenedetect")) if importlib.util.find_spec(mod) is None]
    return f'video extras missing ({", ".join(missing)}); run: pip install -e ".[video,video-youtube]"' if missing else None
