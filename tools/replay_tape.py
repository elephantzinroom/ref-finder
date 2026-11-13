"""DEVELOPER-ONLY: a tape of everything a run receives from the network, and the comparison of two runs' decisions (docs/CLEANUP_PLAN.md step B1).

Every request the app makes goes through the httpx library. `install("record", tape)` puts a recorder under every httpx client: each answer (status, headers, the bytes as they
arrived) is saved in a folder. `install("replay", tape)` answers every request from that folder and never touches the network; a request that is not on the tape fails like a
site that does not answer, and is counted in `tape.misses`. Nothing in src/wrf is changed for this: the recorder sits outside the app.

Folder layout: tape.jsonl (one line per answer: key, status, headers, the name of its body file, or the error) and bodies/<sha1 of the bytes>.
"""

from __future__ import annotations

import csv
import hashlib
import json
import threading
from pathlib import Path

import httpx

BODY_CAP = 64 * 1024 * 1024  # the app itself never reads more than 50 MB of one file; the recorder stops here too
DECISION_COLUMNS = ("final_section", "kept", "deciding_rule")


def key_of(request: httpx.Request) -> str:
    """What identifies a request on the tape: method and address, plus a mark of the body when it has one."""
    body = request.content if request.method not in ("GET", "HEAD") else b""
    return f"{request.method} {request.url}" + (f" #{hashlib.sha1(body).hexdigest()[:12]}" if body else "")


class Tape:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.answers: dict[str, list[dict]] = {}
        self.served: dict[str, int] = {}
        self.misses: list[str] = []
        self._lock = threading.Lock()
        index = self.folder / "tape.jsonl"
        if index.is_file():
            for line in index.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    entry = json.loads(line)
                    self.answers.setdefault(entry["k"], []).append(entry)

    def __len__(self) -> int:
        return sum(len(v) for v in self.answers.values())

    def add(self, key: str, status: int = 0, headers=(), body: bytes = b"", error: str = "", message: str = "", cut: bool = False) -> None:
        with self._lock:
            (self.folder / "bodies").mkdir(parents=True, exist_ok=True)
            name = ""
            if body:
                name = hashlib.sha1(body).hexdigest()
                path = self.folder / "bodies" / name
                if not path.is_file():
                    path.write_bytes(body)
            entry = {"k": key, "status": status, "headers": [[k, v] for k, v in headers], "body": name, "error": error, "message": message, "cut": cut}
            self.answers.setdefault(key, []).append(entry)
            with open(self.folder / "tape.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def next_for(self, key: str) -> dict | None:
        """The next recorded answer for this request: the answers of one address are given in the order they came; after the last one, the last one again."""
        with self._lock:
            entries = self.answers.get(key)
            if not entries:
                self.misses.append(key)
                return None
            n = self.served.get(key, 0)
            self.served[key] = n + 1
            return entries[min(n, len(entries) - 1)]

    def body(self, entry: dict) -> bytes:
        return (self.folder / "bodies" / entry["body"]).read_bytes() if entry.get("body") else b""


def _answer(tape: Tape, request: httpx.Request) -> httpx.Response:
    entry = tape.next_for(key_of(request))
    if entry is None:
        raise httpx.ConnectError("not on the tape (replay never uses the network)", request=request)
    if entry.get("error"):
        cls = getattr(httpx, entry["error"], None)
        if not (isinstance(cls, type) and issubclass(cls, httpx.TransportError)):
            cls = httpx.ConnectError
        raise cls(entry.get("message") or "recorded failure", request=request)
    return httpx.Response(entry["status"], headers=[(k, v) for k, v in entry["headers"]], stream=httpx.ByteStream(tape.body(entry)), request=request)


def _headers(response: httpx.Response) -> list[tuple[str, str]]:
    return [(k.decode("latin-1"), v.decode("latin-1")) for k, v in response.headers.raw]


class ReplayTransport(httpx.BaseTransport):
    def __init__(self, tape: Tape) -> None:
        self.tape = tape

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return _answer(self.tape, request)


class AsyncReplayTransport(httpx.AsyncBaseTransport):
    def __init__(self, tape: Tape) -> None:
        self.tape = tape

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return _answer(self.tape, request)


class RecordTransport(httpx.BaseTransport):
    """Passes every request on to the real transport and saves the answer. The body is saved as it arrived (still compressed when the site compressed it), so replay hands the
    app exactly the same bytes and headers."""

    def __init__(self, tape: Tape, inner: httpx.BaseTransport) -> None:
        self.tape, self.inner = tape, inner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        key = key_of(request)
        try:
            response = self.inner.handle_request(request)
            body, cut = bytearray(), False
            try:
                for chunk in response.stream:
                    body.extend(chunk)
                    if len(body) > BODY_CAP:
                        cut = True
                        break
            finally:
                response.close()
        except httpx.TransportError as exc:
            self.tape.add(key, error=type(exc).__name__, message=str(exc)[:300])
            raise
        headers = _headers(response)
        self.tape.add(key, response.status_code, headers, bytes(body), cut=cut)
        return httpx.Response(response.status_code, headers=headers, stream=httpx.ByteStream(bytes(body)), request=request)

    def close(self) -> None:
        self.inner.close()


class AsyncRecordTransport(httpx.AsyncBaseTransport):
    def __init__(self, tape: Tape, inner: httpx.AsyncBaseTransport) -> None:
        self.tape, self.inner = tape, inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        key = key_of(request)
        try:
            response = await self.inner.handle_async_request(request)
            body, cut = bytearray(), False
            try:
                async for chunk in response.stream:
                    body.extend(chunk)
                    if len(body) > BODY_CAP:
                        cut = True
                        break
            finally:
                await response.aclose()
        except httpx.TransportError as exc:
            self.tape.add(key, error=type(exc).__name__, message=str(exc)[:300])
            raise
        headers = _headers(response)
        self.tape.add(key, response.status_code, headers, bytes(body), cut=cut)
        return httpx.Response(response.status_code, headers=headers, stream=httpx.ByteStream(bytes(body)), request=request)

    async def aclose(self) -> None:
        await self.inner.aclose()


_PATCHED = ("_init_transport", "_init_proxy_transport")
_saved: dict = {}


def install(mode: str, tape: Tape) -> None:
    """Put the tape under EVERY httpx client made from now on (mode "record" or "replay"). `uninstall()` takes it away again."""
    if mode not in ("record", "replay"):
        raise ValueError(mode)
    uninstall()
    for cls, is_async in ((httpx.Client, False), (httpx.AsyncClient, True)):
        for name in _PATCHED:
            original = getattr(cls, name)
            _saved[(cls, name)] = original

            def patched(self, *args, _original=original, _async=is_async, **kwargs):
                if mode == "replay":
                    return AsyncReplayTransport(tape) if _async else ReplayTransport(tape)
                inner = _original(self, *args, **kwargs)
                return AsyncRecordTransport(tape, inner) if _async else RecordTransport(tape, inner)

            setattr(cls, name, patched)


def uninstall() -> None:
    for (cls, name), original in _saved.items():
        setattr(cls, name, original)
    _saved.clear()


# ---- the decisions of a run, and their comparison ------------------------------------------------------------

def decisions(debug_csv: Path, sources_csv: Path | None = None) -> dict:
    """What a run decided, read from its debug table (one row per picture, kept and dropped) and its sources.csv (the board):
    {"pictures": {picture address: {"verdicts": {...}, "final": {...}, "scores": {...}}}, "order": [addresses], "board": [[section, rank, address]]}."""
    pictures: dict[str, dict] = {}
    order: list[str] = []
    with open(debug_csv, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            url = row.get("image_url", "")
            order.append(url)
            pictures[url] = {
                "verdicts": {k: v for k, v in row.items() if k and k.startswith("v_")},
                "final": {k: row.get(k, "") for k in DECISION_COLUMNS},
                "scores": {k: v for k, v in row.items() if k and k.startswith("s_")},
            }
    board: list[list[str]] = []
    if sources_csv is not None and Path(sources_csv).is_file():
        with open(sources_csv, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                board.append([row.get("section", ""), row.get("rank", ""), row.get("image_url", "")])
    return {"pictures": pictures, "order": order, "board": board}


def compare(old: dict, new: dict, scores: bool = True) -> list[str]:
    """Every difference between two runs' decisions, one plain line each; an empty list means nothing changed."""
    out: list[str] = []
    a, b = old["pictures"], new["pictures"]
    for url in a:
        if url not in b:
            out.append(f"picture no longer seen: {url}")
    for url in b:
        if url not in a:
            out.append(f"new picture seen: {url}")
    for url, was in a.items():
        now = b.get(url)
        if now is None:
            continue
        for group in ("final", "verdicts") + (("scores",) if scores else ()):
            for col in sorted(set(was[group]) | set(now[group])):
                x, y = was[group].get(col, ""), now[group].get(col, "")
                if x != y:
                    out.append(f"{group[:-1] if group != 'final' else 'decision'} {col} changed for {url}: {x!r} -> {y!r}")
    if old.get("board") != new.get("board"):
        was_at = {u: (s, r) for s, r, u in old.get("board", [])}
        now_at = {u: (s, r) for s, r, u in new.get("board", [])}
        for u in was_at.keys() | now_at.keys():
            if was_at.get(u) != now_at.get(u):
                out.append(f"board place changed for {u}: {was_at.get(u)} -> {now_at.get(u)}")
    if not out and old.get("order") != new.get("order"):
        out.append("the same pictures and decisions, but the pictures were met in another order")
    return out
