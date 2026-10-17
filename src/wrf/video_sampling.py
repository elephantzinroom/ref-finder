"""Choosing which moments of a video to look at and which frames to keep (pure functions, no video library needed). Used by video.py, which
re-exports every name here."""

from __future__ import annotations

from urllib.parse import urlparse

from wrf import config

SAMPLE_POSITIONS = (0.25, 0.5, 0.75)  # minimum samples per scene (3)
SAMPLE_EVERY = 6.0  # seconds: long scenes get one sample per this much footage
SAMPLES_MAX = 24  # samples per scene, upper bound
PICK_EVERY = 20.0  # seconds of footage per frame a scene may contribute
PICKS_MAX = 6  # frames kept per scene, upper bound
MIN_GAP = 5.0  # seconds between frames kept from the same scene
SEGMENT_SECONDS = 15.0  # longer videos are cut into windows of this length instead (sampling does not need real cuts)


def with_timestamp(url: str, seconds: float) -> str:
    """Deep link to a moment in the video where the site supports it."""
    host = (urlparse(url).hostname or "").lower()
    t = int(seconds)
    if host.endswith("youtube.com"):
        return f"{url}&t={t}s" if "?" in url else f"{url}?t={t}s"
    if host == "youtu.be":
        return f"{url}?t={t}s" if "?" not in url else f"{url}&t={t}s"
    return url


def sample_times(
    scenes: list[tuple[float, float]], max_scenes: int = config.VIDEO_MAX_SCENES
) -> list[list[float]]:
    """Per scene, the timestamps to try: 3 for a short scene, one per ~6 s for a long one
    (a single 150 s demonstration shot must not be judged from 3 frames), at most 24.
    Scenes are thinned evenly if there are too many."""
    return [scene_samples(s, e) for s, e in thin_scenes(scenes, max_scenes)]


def thin_scenes(
    scenes: list[tuple[float, float]], max_scenes: int = config.VIDEO_MAX_SCENES
) -> list[tuple[float, float]]:
    """Keep at most `max_scenes`, spread evenly over the video."""
    if max_scenes > 0 and len(scenes) > max_scenes:
        step = len(scenes) / max_scenes
        return [scenes[int(i * step)] for i in range(max_scenes)]
    return list(scenes)


def scene_samples(start: float, end: float) -> list[float]:
    span = max(0.0, end - start)
    n = min(SAMPLES_MAX, max(len(SAMPLE_POSITIONS), -(-int(span * 1000) // int(SAMPLE_EVERY * 1000))))
    return [round(start + span * (i + 0.5) / n, 3) for i in range(n)]


def picks_for_scene(span: float) -> int:
    """How many frames a scene of `span` seconds may contribute: 1 per ~20 s, 1 to 6."""
    return min(PICKS_MAX, max(1, round(span / PICK_EVERY)))


def pick_frames(
    times: list[float], blur: list[float], fill: list[float], limit: int = 1,
    blur_min: float = config.BLUR_THRESHOLD, fill_min: float = config.VIDEO_FILL_MIN,
    min_gap: float = MIN_GAP,
) -> list[int]:
    """Indexes of up to `limit` frames of one scene. A frame must be sharp enough AND have
    the gun filling the frame; best fill first (ties: sharper), and picks are at least
    `min_gap` seconds apart so one moment is not taken five times."""
    ok = [i for i in range(len(times)) if blur[i] >= blur_min and fill[i] >= fill_min]
    ok.sort(key=lambda i: (fill[i], blur[i]), reverse=True)
    chosen: list[int] = []
    for i in ok:
        if len(chosen) >= limit:
            break
        if all(abs(times[i] - times[j]) >= min_gap for j in chosen):
            chosen.append(i)
    return sorted(chosen)


def pick_frame(times: list[float], blur: list[float], fill: list[float], **kw) -> int | None:
    """The single best frame of a scene, or None (see pick_frames)."""
    picked = pick_frames(times, blur, fill, limit=1, **kw)
    return picked[0] if picked else None


def fixed_windows(duration: float, length: float = SEGMENT_SECONDS) -> list[tuple[float, float]]:
    """Back-to-back windows of `length` seconds covering the clip (the last one may be shorter, at least a third of `length`)."""
    if duration <= 0:
        return []
    count = max(1, int(duration // length))
    edges = [i * length for i in range(count)] + [duration]
    if count > 1 and duration - edges[-2] < length / 3:  # a stub at the end joins the window before it
        edges.pop(-2)
    return list(zip(edges, edges[1:]))
