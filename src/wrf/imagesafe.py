"""Safety of the downloaded files (R27). Always on, no switch:

* the TYPE is checked by the file's own first bytes: only real JPEG, PNG, WebP and GIF files pass (SVG, HTML, ZIP, EXE are rejected even when named .jpg);
* a picture with more than MAX_PIXELS pixels is refused (a decompression bomb) - Pillow's own limit is set to it, and its warning is an error;
* the pictures are opened in a SEPARATE worker process with a time limit (JOB_SECONDS) and a size limit (MAX_BYTES), and - with "Re-save pictures as clean copies" on, the default -
  saved again by the app: JPEG as JPEG (quality 95), everything else as lossless PNG, without the original's metadata (camera data, location) or anything hidden in the file.
A worker that hangs or dies loses only that picture. When no worker process can be started the pictures are opened in the program itself and the report says so.
Set WRF_IN_PROCESS=1 to skip the worker (tests, debugging).
"""

from __future__ import annotations

from wrf import config

import concurrent.futures as cf
import multiprocessing
import os
from dataclasses import dataclass
from pathlib import Path

MAX_PIXELS = config.IMAGESAFE_MAX_PIXELS
MAX_BYTES = config.IMAGESAFE_MAX_BYTES
JOB_SECONDS = config.IMAGESAFE_JOB_SECONDS
JPEG_QUALITY = config.IMAGESAFE_JPEG_QUALITY
WORKERS = config.IMAGESAFE_WORKERS


def sniff(head: bytes) -> str | None:
    """"jpeg" | "png" | "webp" | "gif" from the first bytes of a file, or None (anything else is not accepted as a picture)."""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def kind_of(path: Path) -> str | None:
    try:
        with open(path, "rb") as fh:
            return sniff(fh.read(16))
    except OSError:
        return None


def limit_pillow() -> None:
    """Pillow refuses pictures over MAX_PIXELS (and turns its 'might be a bomb' warning into an error)."""
    import warnings

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)


@dataclass
class Verdict:
    ok: bool
    path: str = ""  # the file to use from now on (the clean copy; a different extension is possible)
    width: int = 0
    height: int = 0
    reason: str = ""


def check_job(src: str, clean: bool) -> Verdict:
    """Runs in the worker: type, size and pixel checks, then (clean) the re-save. Never raises."""
    try:
        limit_pillow()
        from PIL import Image

        path = Path(src)
        if path.stat().st_size > MAX_BYTES:
            return Verdict(False, reason="file too large")
        kind = kind_of(path)
        if kind is None:
            return Verdict(False, reason="not a real picture (file type)")
        with Image.open(path) as im:
            width, height = im.size
            if width * height > MAX_PIXELS:
                return Verdict(False, reason="too many pixels")
            if min(width, height) < 8:
                return Verdict(False, reason="broken picture (under 8 px thick)")
            im.load()
            if not clean:
                return Verdict(True, str(path), width, height)
            out = path.with_suffix(".jpg" if kind == "jpeg" else ".png")
            tmp = path.with_name(path.stem + ".clean.tmp")
            if kind == "jpeg":
                im.convert("RGB").save(tmp, format="JPEG", quality=JPEG_QUALITY, subsampling=0)
            else:
                has_alpha = "A" in im.getbands() or "transparency" in im.info
                (im if im.mode in ("RGB", "RGBA", "L", "LA") else im.convert("RGBA" if has_alpha else "RGB")).save(tmp, format="PNG")
        os.replace(tmp, out)
        if out != path:
            path.unlink(missing_ok=True)
        return Verdict(True, str(out), width, height)
    except Exception as exc:  # a broken or hostile file: this picture only
        return Verdict(False, reason="too many pixels" if "DecompressionBomb" in type(exc).__name__ else type(exc).__name__)


_pool: cf.ProcessPoolExecutor | None = None
_pool_failed = False


def _get_pool() -> cf.ProcessPoolExecutor | None:
    global _pool, _pool_failed
    if _pool_failed or os.environ.get("WRF_IN_PROCESS"):
        return None
    if _pool is None:
        try:
            _pool = cf.ProcessPoolExecutor(max_workers=WORKERS, mp_context=multiprocessing.get_context("spawn"))
        except Exception:
            _pool_failed = True
            return None
    return _pool


def _reset_pool() -> None:
    """Drop the pool AND end its processes (a hung one is not left running)."""
    global _pool
    if _pool is not None:
        procs = list(getattr(_pool, "_processes", {}).values())
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass


def kill_helpers() -> None:
    """Stop, the end of a run, a crash handler: every picture-check process ends now."""
    _reset_pool()


def vet(paths: list[str], clean: bool = True) -> tuple[list[Verdict], bool]:
    """(a verdict per path, whether the worker process was used). A picture the worker cannot finish in JOB_SECONDS is refused."""
    pool = _get_pool()
    if pool is None:
        return [check_job(p, clean) for p in paths], False
    futures = [pool.submit(check_job, p, clean) for p in paths]
    out: list[Verdict] = []
    broken = False
    for fut in futures:
        try:
            out.append(fut.result(timeout=JOB_SECONDS))
        except cf.TimeoutError:
            out.append(Verdict(False, reason="took too long"))
            broken = True
            break
        except Exception:  # the worker died (BrokenProcessPool ...)
            out.append(Verdict(False, reason="worker stopped"))
            broken = True
            break
    if broken:
        _reset_pool()  # a hanging worker must not block the next run
        for fut in futures[len(out):]:
            fut.cancel()
        # 0.21.2: the rest is checked in this program (check_job never raises and has its own size and pixel limits): a worker that stops
        # answering used to make every one of the
        # remaining pictures wait JOB_SECONDS in turn (a Zastava M70 run sat for hours)
        out += [check_job(p, clean) for p in paths[len(out):]]
    return out, True


def vet_records(records: list, clean: bool = True) -> tuple[list, list, bool]:
    """(kept records with their clean file as `path`, [(record, reason)] refused, worker used). Records without a file are refused as "missing"."""
    have = [r for r in records if r.path is not None and Path(r.path).is_file()]
    verdicts, used = vet([str(r.path) for r in have], clean)
    kept, refused = [], [(r, "missing") for r in records if r not in have]
    for rec, v in zip(have, verdicts):
        if v.ok:
            rec.path = Path(v.path)
            rec.width, rec.height = v.width, v.height
            kept.append(rec)
        else:
            refused.append((rec, v.reason))
            try:
                Path(rec.path).unlink(missing_ok=True)  # a refused file never stays in the cache
            except OSError:
                pass
    return kept, refused, used
