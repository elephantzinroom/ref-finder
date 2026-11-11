"""The run in a worker process (0.21.2): a native crash inside a picture library (an access violation, exit code 0xC0000005) cannot be caught by Python and used to take the whole program
down, window included. The search runs in a CHILD process; this module (the parent) forwards its status lines, forwards Stop and watches it.

When the child dies WITHOUT a result and the death is a CONFIRMED native crash (an abnormal exit code and an entry in the child's crash trace file, written by faulthandler), the pictures
the child had noted as being decoded (breadcrumb.py) get one crash counted against them and the run is started again IN A NEW WORKER THAT CONTINUES: the answers of the search queries
(resume.py) and the downloaded pictures are reused, so the restart skips the searching and the downloading. A picture that was in flight at two crashes is skipped from then on.
Stop, closing the program, sleep and power cuts never count against a picture.

    report = supervised.run(gun, "builtin", options, progress)      # options: the keyword arguments of pipeline.run (board_size, allow, deep, debug ...)

The child makes its own provider and CLIP scorer (they are not passed across), applies the same folders (paths.configure / override) and sends back its RunReport."""

from __future__ import annotations

import multiprocessing
import os
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from wrf import jobobject

STOP_GRACE = 60  # seconds a worker gets after Stop to hand back what it has; the picture-check processes are ended at once
MAX_CRASHES = 2  # restarts after a confirmed crash: the second crash is what poisons a picture, the third worker skips it


def looks_like_crash(exitcode: int | None) -> bool:
    """A Windows crash code (0xC0000005 ... as an unsigned or a negative number) or a signal; a normal exit, a kill by taskkill (1) or a missing code is not."""
    return exitcode is not None and (exitcode < 0 or exitcode >= 0xC0000000)


def confirmed_crash(exitcode: int | None, cache_dir) -> bool:
    """The death is a native crash: an abnormal exit code AND the worker's crash trace file holds a fatal-error entry (faulthandler wrote it)."""
    from wrf import breadcrumb

    if not looks_like_crash(exitcode):
        return False
    try:
        text = breadcrumb.trace_file(cache_dir).read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return "fatal" in text and ("exception" in text or "error" in text)


def _child(conn, gun: str, provider_name: str, options: dict, folders: dict, attempt: int, run_id: str) -> None:
    """Runs in the worker process."""
    try:
        from wrf import breadcrumb, paths, settings
        from wrf.__main__ import make_provider
        from wrf.pipeline import run as run_pipeline
        from wrf.resume import ResumeProvider, file_for

        prefs = settings.Settings(**folders["prefs"]) if folders.get("prefs") else settings.load()
        paths.configure(prefs)
        paths.override(*folders.get("override", (None, None, None, None)))
        cache = options.get("cache_dir") or paths.cache_dir()
        os.makedirs(cache, exist_ok=True)
        import faulthandler

        trace_handle = open(breadcrumb.trace_file(cache), "w")  # (kept open for the life of the worker)
        faulthandler.enable(file=trace_handle)  # a native crash writes where it happened: the supervisor's proof
        if os.environ.get("WRF_TEST_KILL"):
            os._exit(1)  # (test hook: a worker that is killed, not crashed: exit code 1 and no crash trace)
        if os.environ.get("WRF_TEST_CRASH"):
            options["_test_crash"] = True
        if options.pop("_test_crash", False) and attempt == 1:  # tests of the supervisor: the first worker dies the way an access violation kills it, WRF_TEST_CRASH_AFTER seconds into the run
            def crash() -> None:
                breadcrumb.start(cache)
                breadcrumb.mark(Path(cache) / "images" / ("0" * 40 + ".jpg"))  # a picture "being decoded"
                trace_handle.write("Windows fatal exception: access violation\n")
                trace_handle.flush()
                os._exit(-1073741819)

            threading.Timer(float(os.environ.get("WRF_TEST_CRASH_AFTER", "0.2")), crash).start()
        provider, score_fn = make_provider(provider_name)
        if provider_name == "builtin" and prefs.searxng_on:  # (0.27, Advanced) the user's own SearXNG as an extra engine; the built-in search carries on alone if it stops answering
            from wrf.providers.combined import CombinedProvider
            from wrf.providers.searxng import SearXNGProvider

            provider = CombinedProvider(provider, SearXNGProvider(base_url=prefs.searxng_url))
        provider = ResumeProvider(provider, file_for(cache, run_id))  # a restarted worker is answered from the file

        def listen() -> None:
            try:
                while True:
                    if conn.recv() == "stop":
                        from wrf import runctl

                        runctl.current().cancel("stopped by the user")
                        from wrf import imagesafe

                        imagesafe.kill_helpers()  # Stop: the picture-check processes end now, not when their current picture is done
            except (EOFError, OSError):
                os._exit(1)  # the window / parent is gone: a worker never outlives it

        threading.Thread(target=listen, daemon=True).start()
        report = run_pipeline(gun, provider, score_fn=score_fn, progress=lambda m: conn.send(("progress", m)), **options)
        report.resumed = provider.replayed
        conn.send(("done", report))
        from wrf import imagesafe

        imagesafe.kill_helpers()
    except BaseException as exc:  # noqa: BLE001 - everything is told to the parent
        try:
            conn.send(("raise", exc))
        except Exception:
            conn.send(("error", f"{type(exc).__name__}: {exc}"))
    finally:
        try:
            conn.close()
        except OSError:
            pass


def _cache_of(options: dict, folders: dict | None) -> Path:
    """The picture cache folder the worker uses (the same rules as the worker's own: an explicit option, else the Preferences / command-line folders)."""
    from wrf import paths, settings

    if options.get("cache_dir"):
        return Path(options["cache_dir"])
    prefs = settings.Settings(**folders["prefs"]) if folders and folders.get("prefs") else settings.load()
    paths.configure(prefs)
    paths.override(*((folders or {}).get("override", (None, None, None, None))))
    return Path(paths.cache_dir())


def run(gun: str, provider_name: str, options: dict, progress: Callable[[str], None] = lambda m: None, *, folders: dict | None = None, control=None):
    """The RunReport of a search run in a worker process; the exceptions of the run (a name that is not a gun ...) are raised here. `control`: the RunControl whose Stop is forwarded."""
    from wrf import breadcrumb, resume
    from wrf.pipeline import PLAIN_FAILURE, RunFailed

    ctx = multiprocessing.get_context("spawn")
    run_id = uuid.uuid4().hex[:12]
    cache = _cache_of(options, folders)
    crashes, restart_began = 0, None
    try:
        for attempt in range(1, MAX_CRASHES + 3):
            parent, child = ctx.Pipe()
            proc = ctx.Process(target=_child, args=(child, gun, provider_name, dict(options), folders or {}, attempt, run_id))  # (not a daemon: the picture checks start their own helper processes)
            proc.start()
            child.close()
            job = jobobject.Job()  # the worker and every helper it starts: ended together when this lets go (also when this program dies)
            job.add(proc.pid)
            result, stop_sent, stop_at = None, False, 0.0
            while True:
                try:
                    if parent.poll(0.25):
                        kind, payload = parent.recv()
                        if kind == "progress":
                            progress(payload)
                            continue
                        result = (kind, payload)
                        break
                except (EOFError, OSError):
                    break
                if control is not None and control.cancelled and not stop_sent:
                    try:
                        parent.send("stop")
                    except OSError:
                        pass
                    stop_sent, stop_at = True, time.monotonic()
                if control is not None and control.kill_at is not None and time.monotonic() > control.kill_at and proc.is_alive():
                    proc.terminate()  # (0.28) the window was closed: the worker is ended now, not after the current stage
                if stop_sent and time.monotonic() - stop_at > STOP_GRACE and proc.is_alive():
                    proc.terminate()  # (Stop must end the worker and its helpers: a worker that has not finished its partial board in STOP_GRACE seconds is ended)
                if not proc.is_alive() and not parent.poll(0):
                    break
            proc.join(timeout=30)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)
            job.close()  # whatever the worker left behind (picture-check processes of a crashed one ...) ends here
            if result is not None:
                kind, payload = result
                if kind == "done":
                    if attempt > 1:
                        payload.partial = True  # "Some pictures could not be processed; the board was built from the rest."
                        payload.crash_recovered = True
                        payload.restart_seconds = round(time.monotonic() - restart_began) if restart_began else 0  # how long the restarted worker needed
                    return payload
                if kind == "raise":
                    raise payload
                raise RunFailed(PLAIN_FAILURE)
            # the worker died without a result
            if (control is not None and control.cancelled) or not confirmed_crash(proc.exitcode, cache):
                raise RunFailed(PLAIN_FAILURE)  # (Stop, a kill, a power cut ...: nothing is counted against any picture)
            crashes += 1
            breadcrumb.save_crash_note(cache, proc.exitcode)  # for "Save debug files": what the crash trace said and which pictures were being decoded
            counted = breadcrumb.record_crash(cache, breadcrumb.inflight(cache))
            if crashes > MAX_CRASHES:
                raise RunFailed(PLAIN_FAILURE)
            skipped = sum(1 for n in counted.values() if n >= breadcrumb.POISON_AFTER)
            progress("a picture library crashed: continuing in a new worker" + (f", without {skipped} picture(s) it crashed on twice" if skipped else ""))
            restart_began = time.monotonic()
        raise RunFailed(PLAIN_FAILURE)
    finally:
        try:
            resume.file_for(cache, run_id).unlink(missing_ok=True)
        except OSError:
            pass
