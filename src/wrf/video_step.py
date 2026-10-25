"""The "Include video frames" step of a run (V1): frames from free video archives that allow downloading, and from the user's own video files.

Online sources are only the ones in video_archive.py (open-licence items; the licence goes to sources.csv). The user's own files ("Add video file...",
--video-file) go through the same frame picking and then the same checks, filters and sorting as every other picture. One bad video never stops the run;
the reasons are kept in the result. YouTube is NOT a source here (developer-only: video_youtube.py).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from wrf import config, runctl, video, video_archive
from wrf.models import Candidate


@dataclass
class StepResult:
    candidates: list[Candidate] = field(default_factory=list)
    found: int = 0  # open-licence videos the archive search returned
    downloaded: int = 0
    own_files: int = 0  # the user's files that gave frames
    frames: int = 0
    errors: list[str] = field(default_factory=list)
    archives: bool = False  # the archives were asked (the option is on)
    problem: str = ""  # video frames could not be used at all (a plain sentence)

    def note(self) -> str:
        """One line for the run summary and the window."""
        if self.problem:
            return f"Video frames: {self.problem}"
        parts = []
        if self.archives:
            parts.append(f"{self.downloaded} of {self.found} open-licence videos from archive.org" if self.found or self.downloaded else "no open-licence video found on archive.org")
        if self.own_files:
            parts.append(f"{self.own_files} of your video files")
        if not parts:
            parts.append("none of your video files gave frames")
        text = f"Video frames: {', '.join(parts)}; {self.frames} frames passed to the checks."
        return text + (f" ({len(self.errors)} video{'s' if len(self.errors) != 1 else ''} could not be used.)" if self.errors else "")


def run(gun: str, *, use_archives: bool, files, work_dir: Path, progress: Callable[[str], None], fetcher=None,
        fill_fn: video.FillFn = video.clip_fill, max_videos: int = config.VIDEO_MAX_VIDEOS) -> StepResult:
    """Frames of up to `max_videos` archive videos about `gun` (when `use_archives`) and of every file in `files`."""
    out = StepResult(archives=use_archives)
    files = [Path(f) for f in files or ()]
    if not (use_archives or files):
        return out
    out.problem = video.check_extras() or ""
    if out.problem:
        return out
    if not video.ffmpeg_available():
        progress("ffmpeg not found; using OpenCV for frame extraction")
    frames_dir = work_dir / "frames"
    if use_archives:
        _archives(gun, out, work_dir, frames_dir, progress, fetcher, fill_fn, max_videos)
    for path in files:
        if runctl.current().stop_requested():
            break
        progress(f"picking frames from {path.name}")
        try:
            frames = video.frames_from_video(path, path.resolve().as_uri(), frames_dir, fill_fn, title=path.name)
        except Exception as exc:  # a broken or unreadable file never stops the run
            out.errors.append(f"{path.name}: {type(exc).__name__}: {exc}"[:200])
            continue
        out.own_files += bool(frames)
        out.candidates += frames
        out.frames += len(frames)
    return out


def _archives(gun, out: StepResult, work_dir: Path, frames_dir: Path, progress, fetcher, fill_fn, max_videos: int) -> None:
    if fetcher is None:
        from wrf import expand, guard

        fetcher = guard.PageFetcher(max_bytes=expand.PAGE_BYTES)
    progress("searching free video archives")
    hits = video_archive.search(gun, fetcher)
    out.found = len(hits)
    for hit in hits:
        if out.downloaded >= max_videos or runctl.current().stop_requested():
            break
        try:
            if not video_archive.resolve(hit, fetcher):
                out.found -= 1  # no video file we can read, or too long / too big
                continue
            progress(f"downloading video: {hit.title[:50]}")
            path = video_archive.download(hit, work_dir / "videos", fetcher)
            out.downloaded += 1
            progress("picking frames")
            frames = video.frames_from_video(path, hit.url, frames_dir, fill_fn,
                                             title=f"{hit.title} ({hit.author})" if hit.author else hit.title, licence=f"{hit.licence} (Internet Archive)")
        except Exception as exc:
            out.errors.append(f"{hit.url}: {type(exc).__name__}: {exc}"[:200])
            continue
        out.candidates += frames
        out.frames += len(frames)
