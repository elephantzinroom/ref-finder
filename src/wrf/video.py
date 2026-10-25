"""Video frames: a video file -> PySceneDetect scenes -> ffmpeg frames -> keep sharp frames where the gun fills the frame -> Candidates that go
through the normal checks, filters and sorting like any other image.

Where the videos come from is video_step.py (free archives that allow downloading, and the user's own files). The YouTube path (yt-dlp) is
video_youtube.py: developer-only, never in the installer. Needs PySceneDetect and the ffmpeg program (OpenCV is used if ffmpeg is missing).
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import cv2

from wrf import checks, config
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


# -- orchestration -----------------------------------------------------------------

def frames_from_video(
    path: Path, video_url: str, frames_dir: Path, fill_fn: FillFn = clip_fill,
    max_scenes: int = config.VIDEO_MAX_SCENES, title: str = "", licence: str = "",
) -> list[Candidate]:
    """Pick at most one good frame per scene and return them as Candidates (`title` and the video's own `licence` go to sources.csv)."""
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
                                 None, None, "video", timestamp=kept_times[best], title=title, licence=licence))
    return out


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def check_extras() -> str | None:
    """None if PySceneDetect is installed, else a plain instruction."""
    try:
        __import__("scenedetect")
    except ImportError:
        return 'video extra missing (scenedetect); run: pip install -e ".[video]"'
    return None
