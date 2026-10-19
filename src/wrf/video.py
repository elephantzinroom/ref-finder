"""OPTIONAL video-frame source: `wrf "<gun>" --video`. Not part of the core pipeline.

search videos (SearXNG `videos` category) -> yt-dlp (video stream only) -> PySceneDetect
scenes -> ffmpeg frames -> keep sharp frames where the gun fills the frame -> Candidates
that go through the normal checks, filters and sorting like any other image.

NOTE: YouTube's terms restrict downloading. This module stays optional, off by default and
must be reviewed before the app is sold (docs/DECISIONS.md). Needs the `[video]` extra
(yt-dlp, PySceneDetect) and the ffmpeg program on PATH (OpenCV is used if ffmpeg is missing).
"""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import cv2

from wrf import checks, config, runctl
from wrf.models import Candidate
from wrf.video_sampling import (  # noqa: F401  (re-exported: tests and callers use video.<name>)
    SAMPLE_POSITIONS,
    SAMPLE_EVERY,
    SAMPLES_MAX,
    PICK_EVERY,
    PICKS_MAX,
    MIN_GAP,
    with_timestamp,
    sample_times,
    thin_scenes,
    scene_samples,
    picks_for_scene,
    pick_frames,
    pick_frame,
    SEGMENT_SECONDS,
    fixed_windows,
)

FILL_PROMPTS = (
    "a gun filling most of the frame",
    "a gun small in the frame in a large scene",
    "a person or a room with no gun in view",
)

FillFn = Callable[[list[Path]], list[float]]


@dataclass
class VideoResult:
    candidates: list[Candidate] = field(default_factory=list)
    found: int = 0  # video pages the search returned
    downloaded: int = 0
    frames: int = 0
    errors: list[str] = field(default_factory=list)


# -- pure helpers ------------------------------------------------------------------


# -- external tools ----------------------------------------------------------------

SCENE_DETECT_MAX_SECONDS = 60.0  # PySceneDetect decodes every frame (~40 frames/s here: 13 minutes for an 18-minute 1080p video)


def clip_seconds(path: Path) -> float:
    cap = cv2.VideoCapture(str(path))
    try:
        frames, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
    finally:
        cap.release()
    return frames / fps if fps and frames > 0 else 0.0


def find_scenes(path: Path) -> list[tuple[float, float]]:
    """Scene (start, end) seconds: PySceneDetect for a short clip (the whole clip if no cut is found), fixed windows for a long one."""
    duration = clip_seconds(path)
    if duration > SCENE_DETECT_MAX_SECONDS:
        return fixed_windows(duration)
    from scenedetect import ContentDetector, detect

    def secs(tc) -> float:  # `.seconds` in PySceneDetect 0.7, get_seconds() before
        return float(tc.seconds if hasattr(tc, "seconds") else tc.get_seconds())

    scenes = [(secs(s), secs(e)) for s, e in detect(str(path), ContentDetector())]
    if scenes:
        return scenes
    return [(0.0, duration)] if duration else []


def extract_frame(video: Path, seconds: float, dest: Path) -> bool:
    """Save one frame as an image: ffmpeg if installed, else OpenCV."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{seconds:.3f}",
               "-i", str(video), "-frames:v", "1", "-q:v", "2", str(dest)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)
            return dest.is_file() and dest.stat().st_size > 0
        except (subprocess.SubprocessError, OSError):
            return False
    cap = cv2.VideoCapture(str(video))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        ok, frame = cap.read()
    finally:
        cap.release()
    return bool(ok) and cv2.imwrite(str(dest), frame)


@lru_cache(maxsize=1)
def _fill_bank():
    from wrf import classify

    return classify._encode_text(FILL_PROMPTS), classify.text_bank("video").logit_scale


def clip_fill(paths: list[Path]) -> list[float]:
    """CLIP probability that the gun fills the frame, one value per image."""
    from wrf import classify

    if not paths:
        return []
    bank, scale = _fill_bank()
    feats = classify.encode_images(paths)
    return [float(v) for v in classify.softmax(scale * feats @ bank.T)[:, 0]]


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


# -- orchestration -----------------------------------------------------------------

def frames_from_video(
    path: Path, video_url: str, frames_dir: Path, fill_fn: FillFn = clip_fill,
    max_scenes: int = config.VIDEO_MAX_SCENES,
) -> list[Candidate]:
    """Pick at most one good frame per scene and return them as Candidates."""
    domain = (urlparse(video_url).hostname or "video").lower().removeprefix("www.")
    out: list[Candidate] = []
    for start, end in thin_scenes(find_scenes(path), max_scenes):
        times = scene_samples(start, end)
        files: list[Path] = []
        kept_times: list[float] = []
        for t in times:
            dest = frames_dir / f"{path.stem}_{int(t * 1000):08d}.jpg"
            if dest.is_file() or extract_frame(path, t, dest):
                files.append(dest)
                kept_times.append(t)
        if not files:
            continue
        blur = []
        for f in files:
            img = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
            blur.append(checks.laplacian_variance(img) if img is not None else 0.0)
        fill = fill_fn(files)
        for best in pick_frames(kept_times, blur, fill, limit=picks_for_scene(end - start)):
            out.append(Candidate(files[best].resolve().as_uri(), video_url, domain,
                                 None, None, "video", timestamp=kept_times[best]))
    return out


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


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def check_extras() -> str | None:
    """None if the optional pieces are installed, else a plain instruction."""
    missing = []
    for mod, pip_name in (("yt_dlp", "yt-dlp"), ("scenedetect", "scenedetect")):
        try:
            __import__(mod)
        except ImportError:
            missing.append(pip_name)
    if missing:
        return f'video extras missing ({", ".join(missing)}); run: pip install -e ".[video]"'
    return None

