"""Offline provider: serves the synthetic images from tests/fixtures/manifest.json.

No network and no API cost. Image URLs are file:// URIs, which download.py can read.
"""

from __future__ import annotations

import json
from pathlib import Path

from wrf.config import PROJECT_ROOT
from wrf.models import Candidate, Scores

DEFAULT_DIR = PROJECT_ROOT / "tests" / "fixtures"


def fixture_scorer(fixtures_dir: Path | None = None):
    """Return a score_fn that reads CLIP-style scores from the manifest (no torch).

    Used by `wrf --provider fixtures`: the synthetic images are not real guns, so real
    CLIP would reject all of them. Images without a `clip` block score as wrong gun.
    """
    directory = Path(fixtures_dir or DEFAULT_DIR)

    def score(records, gun):
        entries = {
            e["file"]: e.get("clip")
            for e in json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["images"]
        }
        for rec in records:
            clip = entries.get(rec.candidate.image_url.rsplit("/", 1)[-1]) or {}
            blur, blurry, small = rec.scores.blur, rec.scores.blurry, rec.scores.small
            rec.scores = Scores(
                right_gun=clip.get("right_gun", 0.0),
                angle=dict(clip.get("angle", {})),
                closeup=clip.get("closeup", 0.0),
                worn=clip.get("worn", 0.0),
                unsafe=clip.get("unsafe", 0.0),
                blood=clip.get("blood", 0.0),
                oblique=clip.get("oblique", 0.0),
                collage=clip.get("collage", 0.0),
                fake=clip.get("fake", 0.0),
                disassembled=clip.get("disassembled", 0.0),
                clutter=clip.get("clutter", 0.0),
                blur=blur,
                blurry=blurry,
                small=small,
            )
        return records

    return score


class FixturesProvider:
    name = "fixtures"

    def __init__(self, fixtures_dir: Path | None = None):
        self.dir = Path(fixtures_dir or DEFAULT_DIR)

    def _load(self) -> list[dict]:
        manifest = self.dir / "manifest.json"
        if not manifest.is_file():
            raise FileNotFoundError(f"fixtures manifest not found: {manifest}")
        return json.loads(manifest.read_text(encoding="utf-8"))["images"]

    def search(
        self,
        query: str,
        site: str | None = None,
        limit: int = 50,
        *,
        engines: str | None = None,
        language: str | None = None,
    ) -> list[Candidate]:
        """The query, engines and language are ignored (offline); `site` filters by domain."""
        out: list[Candidate] = []
        for entry in self._load():
            domain = entry["domain"]
            if site and domain != site and not domain.endswith("." + site):
                continue
            out.append(
                Candidate(
                    image_url=(self.dir / entry["file"]).resolve().as_uri(),
                    page_url=entry.get("page_url"),
                    domain=domain,
                    width=entry.get("width"),
                    height=entry.get("height"),
                    source=self.name,
                    title=entry.get("title", ""),
                )
            )
        return out[:limit]
