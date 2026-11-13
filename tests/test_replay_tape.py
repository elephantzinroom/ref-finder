"""The developer's record / replay tape (tools/replay_tape.py, docs/CLEANUP_PLAN.md step B1): what is recorded comes back the same, replay never uses the network,
and the comparison of two runs' decisions names every difference."""

from __future__ import annotations

import asyncio
import gzip
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import replay_tape  # noqa: E402


@pytest.fixture(autouse=True)
def _clean():
    yield
    replay_tape.uninstall()


def site(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/gone":
        raise httpx.ConnectTimeout("no answer", request=request)
    if request.url.path == "/packed":
        return httpx.Response(200, headers={"content-encoding": "gzip", "content-type": "text/html"}, content=gzip.compress(b"<title>packed page</title>"))
    if request.url.path == "/count":
        site.calls += 1
        return httpx.Response(200, text=f"answer {site.calls}")
    return httpx.Response(404 if request.url.path == "/none" else 200, headers={"x-kind": "plain"}, content=b"picture bytes " + request.url.path.encode())


def record(tmp_path, paths, method="GET", **kwargs):
    site.calls = 0
    tape = replay_tape.Tape(tmp_path)
    replay_tape.install("record", tape)
    out = []
    with httpx.Client(transport=httpx.MockTransport(site)) as client:
        for p in paths:
            try:
                r = client.request(method, "https://s.example" + p, **kwargs)
                out.append((r.status_code, r.content, r.headers.get("x-kind")))
            except httpx.TransportError as exc:
                out.append(type(exc).__name__)
    replay_tape.uninstall()
    return out


def replay(tmp_path, paths, method="GET", **kwargs):
    tape = replay_tape.Tape(tmp_path)
    replay_tape.install("replay", tape)
    out = []
    with httpx.Client() as client:  # no transport given: without the tape this would go to the network
        for p in paths:
            try:
                r = client.request(method, "https://s.example" + p, **kwargs)
                out.append((r.status_code, r.content, r.headers.get("x-kind")))
            except httpx.TransportError as exc:
                out.append(type(exc).__name__)
    return out, tape


def test_what_was_recorded_comes_back_the_same(tmp_path):
    paths = ["/a.jpg", "/none", "/packed", "/gone"]
    live = record(tmp_path, paths)
    again, tape = replay(tmp_path, paths)
    assert again == live
    assert live[2][1] == b"<title>packed page</title>"  # a compressed page is unpacked by the client both times
    assert live[3] == "ConnectTimeout" and tape.misses == []


def test_replay_never_uses_the_network(tmp_path):
    record(tmp_path, ["/a.jpg"])
    again, tape = replay(tmp_path, ["/never-asked.jpg"])
    assert again == ["ConnectError"] and tape.misses == ["GET https://s.example/never-asked.jpg"]


def test_answers_of_one_address_keep_their_order(tmp_path):
    live = record(tmp_path, ["/count", "/count"])
    again, _ = replay(tmp_path, ["/count", "/count", "/count"])
    assert [a[1] for a in live] == [b"answer 1", b"answer 2"]
    assert [a[1] for a in again] == [b"answer 1", b"answer 2", b"answer 2"]  # after the last recorded answer, the last one again


def test_a_request_body_is_part_of_the_key(tmp_path):
    record(tmp_path, ["/a.jpg"], method="POST", content=b"one")
    same, _ = replay(tmp_path, ["/a.jpg"], method="POST", content=b"one")
    other, _ = replay(tmp_path, ["/a.jpg"], method="POST", content=b"two")
    assert same[0][0] == 200 and other == ["ConnectError"]


def test_async_clients_are_taped_too(tmp_path):
    async def fetch(transport=None):
        async with httpx.AsyncClient(**({"transport": transport} if transport else {})) as client:
            r = await client.get("https://s.example/b.jpg")
            return r.status_code, r.content

    replay_tape.install("record", replay_tape.Tape(tmp_path))
    live = asyncio.run(fetch(httpx.MockTransport(site)))
    replay_tape.install("replay", replay_tape.Tape(tmp_path))
    assert asyncio.run(fetch()) == live == (200, b"picture bytes /b.jpg")


def test_uninstall_gives_httpx_back(tmp_path):
    before = httpx.Client._init_transport, httpx.AsyncClient._init_transport
    replay_tape.install("replay", replay_tape.Tape(tmp_path))
    assert httpx.Client._init_transport is not before[0]
    replay_tape.uninstall()
    assert (httpx.Client._init_transport, httpx.AsyncClient._init_transport) == before


def table(tmp_path, name, rows, board=()):
    debug, sources = tmp_path / f"{name}_debug.csv", tmp_path / f"{name}_sources.csv"
    head = ["image_url", "v_airsoft", "v_name_rival", "s_right_gun", "final_section", "kept", "deciding_rule"]
    debug.write_text("\n".join([",".join(head)] + [",".join(r) for r in rows]) + "\n", encoding="utf-8-sig")
    sources.write_text("\n".join(["file,section,rank,image_url"] + [",".join(b) for b in board]) + "\n", encoding="utf-8")
    return replay_tape.decisions(debug, sources)


def test_compare_names_every_difference(tmp_path):
    a = table(tmp_path, "a", [["u1", "ok", "ok", "0.9", "side", "yes", "placed"], ["u2", "DROP: toy", "", "", "", "no", "airsoft: toy"]], [["1.jpg", "side", "1", "u1"]])
    same = table(tmp_path, "same", [["u1", "ok", "ok", "0.9", "side", "yes", "placed"], ["u2", "DROP: toy", "", "", "", "no", "airsoft: toy"]], [["1.jpg", "side", "1", "u1"]])
    b = table(tmp_path, "b", [["u1", "ok", "ok", "0.8", "angles", "yes", "placed"], ["u3", "ok", "ok", "0.5", "", "no", "cut"]], [["1.jpg", "angles", "1", "u1"]])
    assert replay_tape.compare(a, same) == []
    diff = "\n".join(replay_tape.compare(a, b))
    assert "picture no longer seen: u2" in diff and "new picture seen: u3" in diff
    assert "decision final_section changed for u1: 'side' -> 'angles'" in diff and "score s_right_gun changed for u1" in diff
    assert "board place changed for u1: ('side', '1') -> ('angles', '1')" in diff
    assert not any("score" in line for line in replay_tape.compare(a, b, scores=False))


def test_compare_notices_a_changed_order_alone(tmp_path):
    rows = [["u1", "ok", "ok", "0.9", "side", "yes", "placed"], ["u2", "ok", "ok", "0.8", "side", "yes", "placed"]]
    assert replay_tape.compare(table(tmp_path, "a", rows), table(tmp_path, "b", rows[::-1])) == ["the same pictures and decisions, but the pictures were met in another order"]


@pytest.mark.skipif(not os.environ.get("WRF_REPLAY"), reason="the replay of the recorded runs takes minutes and needs the recordings: set WRF_REPLAY=1 (and WRF_RECORDINGS) to run it")
def test_recorded_runs_are_unchanged():
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "record_run.py"), "check"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stdout[-4000:]
