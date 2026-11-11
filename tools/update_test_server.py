"""DEVELOPER-ONLY (0.28): a tiny server on THIS PC that serves version.json for testing the update check without GitHub.

    python tools/update_test_server.py --case newer            # then, in another window:  $env:WRF_VERSION_URL = "http://127.0.0.1:8765/version.json"; wrf-ui
    http://127.0.0.1:8765/switch?case=same                     # change the case while it runs

Cases: newer (a higher version), same, older (this build is ahead of the file), bad_json (not JSON), no_version (JSON without a version), 404, slow (answers after 6 s: the
check's 5-second timeout), error (HTTP 500). "offline" is simply this server not running (the address then refuses the connection).
Listens on 127.0.0.1 only. No keys, no accounts."""

from __future__ import annotations

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wrf import version  # noqa: E402

CASES = ("newer", "same", "older", "bad_json", "no_version", "404", "slow", "error")
STATE = {"case": "newer"}


def bump(text: str, part: int, to: int | None = None) -> str:
    nums = [int(x) for x in text.split(".")]
    nums[part] = nums[part] + 1 if to is None else to
    return ".".join(str(n) for n in nums)


def body(case: str) -> bytes:
    current = version.version()
    if case == "bad_json":
        return b"<html>this is not json</html>"
    if case == "no_version":
        return json.dumps({"date": "2026-11-11"}).encode()
    published = {"newer": bump(current, 1), "same": current, "older": "0.1.0", "slow": bump(current, 1)}.get(case, current)
    return json.dumps({"version": published, "date": "2026-11-11", "whats_new": "Test server: a made-up release.", "url": "http://127.0.0.1/download",
                       "changelog_url": "http://127.0.0.1/changelog", "data": {"gun_table": "2099-01-01"}}).encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/switch":
            case = (parse_qs(url.query).get("case") or [""])[0]
            if case in CASES:
                STATE["case"] = case
            self._send(200, f"case = {STATE['case']}\n".encode(), "text/plain")
            return
        case = STATE["case"]
        if case == "404":
            self._send(404, b"not found", "text/plain")
        elif case == "error":
            self._send(500, b"server error", "text/plain")
        else:
            if case == "slow":
                time.sleep(6)
            self._send(200, body(case), "application/json")

    def _send(self, code: int, data: bytes, kind: str) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass

    def log_message(self, *_) -> None:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--case", choices=CASES, default="newer")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    STATE["case"] = args.case
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"serving http://127.0.0.1:{args.port}/version.json  (case: {args.case}; /switch?case=... changes it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
