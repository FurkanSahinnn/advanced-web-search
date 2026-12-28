#!/usr/bin/env python3
"""Start an installed app and check that the UI and the API answer.

    python scripts/smoke_test.py advanced-web-search
    python scripts/smoke_test.py ./start.sh

`--no-browser --port <free port>` is added to the command. The app gets an empty
data directory. Standard library only, so that any Python can run it.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

START_TIMEOUT = 180.0


def _get(url: str) -> bytes:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=10) as resp:
        return resp.read()


def _wait_for_health(url: str, proc: subprocess.Popen) -> dict:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"FAIL: the app exited early with code {proc.returncode}")
        try:
            return json.loads(_get(f"{url}/api/health"))
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"FAIL: no answer from {url} within {START_TIMEOUT:.0f} s")


def _stop(proc: subprocess.Popen) -> None:
    if os.name == "nt":  # terminate() would leave the children of a script running
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.terminate()
    proc.wait(timeout=30)


def main() -> int:
    command = sys.argv[1:]
    if not command:
        print(__doc__)
        return 2
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data_dir:
        proc = subprocess.Popen(
            [*command, "--port", str(port), "--no-browser"],
            env={**os.environ, "AWSEARCH_DATA_DIR": data_dir},
        )
        try:
            health = _wait_for_health(url, proc)
            assert health["status"] == "ok", health
            page = _get(f"{url}/").decode()
            scripts = re.findall(r'src="(/assets/[^"]+\.js)"', page)
            assert "<title>Advanced Web Search" in page and scripts, "the web UI is missing"
            for script in scripts:
                assert len(_get(url + script)) > 1000, f"{script} is empty"
        finally:
            _stop(proc)
    print(f"OK: version {health['version']} serves the UI and the API")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
