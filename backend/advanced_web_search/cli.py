"""Command-line entrypoint: `advanced-web-search` / `python -m advanced_web_search`.

`serve` is the default command, so `advanced-web-search --port 9000` works as it
always has. A new command needs one `Command` entry in `COMMANDS`.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import signal
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

if sys.argv[1:2] == ["mcp"]:
    # An agent starts the MCP server inside the project it works on. The .env and data
    # folder there are not ours, and importing the settings would read them.
    os.chdir(Path.home())

from . import __version__, paths
from .config import get_settings

PROG = "advanced-web-search"
_TITLE = "Advanced Web Search"

# A cold start imports litellm and langgraph, which takes a while on slow disks.
_BROWSER_WAIT_SECONDS = 120.0


@dataclass(frozen=True)
class Command:
    """One subcommand. `run` returns the process exit code.

    Keep imports of heavy modules inside `run`: every command, `--help`
    included, loads this file.
    """

    name: str
    help: str
    configure: Callable[[argparse.ArgumentParser], None]
    run: Callable[[argparse.Namespace], int]


# --------------------------------------------------------------------------- #
# serve
# --------------------------------------------------------------------------- #

def _configure_serve(parser: argparse.ArgumentParser) -> None:
    settings = get_settings()
    parser.add_argument("--host", default=settings.host, help="Bind host (default: %(default)s)")
    parser.add_argument(
        "--port",
        type=int,
        default=settings.port,
        help="Bind port, 0 picks a free one (default: %(default)s)",
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="Do not open a web browser on start."
    )
    parser.add_argument(
        "--reload", action="store_true", help="Auto-reload on code changes (development)."
    )


def _base_url(host: str, port: int) -> str:
    """The URL to open. A wildcard bind address is not one a browser can visit."""
    if host in ("0.0.0.0", "::"):
        host = "localhost"
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


def _get(url: str, timeout: float) -> bytes:
    # No proxy: HTTP_PROXY must not send a request for this machine elsewhere.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as resp:
        return resp.read(200_000)


def _running_version(url: str, timeout: float = 2.0) -> str | None:
    """Version of the Advanced Web Search that answers at `url`, else None."""
    try:
        health = json.loads(_get(f"{url}/api/health", timeout))
        if health.get("status") != "ok" or "version" not in health:
            return None
        # The page names the app, which a bare {"status": "ok"} does not.
        if _TITLE.encode() not in _get(f"{url}/", timeout):
            return None
        return str(health["version"])
    except Exception:
        return None


def _accepts_connections(host: str, port: int) -> bool:
    target = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    try:
        with socket.create_connection((target, port), timeout=0.5):
            return True
    except OSError:
        return False


def _bind_error(host: str, port: int) -> OSError | None:
    """Try the bind the server is about to do, None when it works."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            if os.name == "nt":
                # There, SO_REUSEADDR would let us share a port that is in use.
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        return None
    except OSError as exc:
        return exc


def _free_port(host: str) -> int:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass  # headless machine: the banner shows the URL


def _open_when_ready(url: str, stop: threading.Event) -> None:
    """Open the browser once the server answers, never before."""
    deadline = time.monotonic() + _BROWSER_WAIT_SECONDS
    while not stop.is_set() and time.monotonic() < deadline:
        try:
            _get(f"{url}/api/health", 2.0)
        except Exception:
            stop.wait(0.2)
            continue
        _open_browser(url)
        return


def _banner(url: str) -> None:
    data_dir = get_settings().data_path
    line = "=" * 60
    print(line)
    print(f"  {_TITLE} {__version__} - local-first deep research")
    print(f"  Open:  {url}")
    print(f"  Data:  {data_dir} ({paths.describe_data_dir(data_dir)})")
    if local := paths.unused_local_data():
        print(f"  Note:  {local} holds another database, which is not used.")
        print("         If it is yours, set AWSEARCH_DATA_DIR to that folder to open it.")
    for env_file in paths.loaded_env_files:
        print(f"  Env:   {env_file}")
    print("  Press Ctrl+C to stop.")
    print(line, flush=True)


def _error(message: str) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


def _serve(args: argparse.Namespace) -> int:
    host, port = args.host, args.port
    try:
        port = port or _free_port(host)
    except OSError as exc:
        return _error(f"cannot listen on {host}: {exc}")
    url = _base_url(host, port)

    bind_error = _bind_error(host, port)
    # Connecting as well: macOS lets us bind 127.0.0.1 next to a 0.0.0.0 listener.
    if (bind_error and bind_error.errno == errno.EADDRINUSE) or _accepts_connections(host, port):
        running = _running_version(url)
        if running is None:
            return _error(
                f"port {port} is already used by another program. "
                f"Start on another port, for example: {PROG} --port {_free_port(host)}"
            )
        print(f"{_TITLE} {running} is already running at {url}")
        if running != __version__:
            print(f"This is version {__version__}: stop the other one first to use it.")
        if not args.no_browser:
            _open_browser(url)
        return 0
    if bind_error:
        return _error(f"cannot listen on {host}:{port}: {bind_error}. Try another --port or --host.")

    try:
        _banner(url)
    except OSError as exc:
        return _error(
            f"cannot create the data directory: {exc}. Set AWSEARCH_DATA_DIR to a writable folder."
        )

    # The app reads its address from the settings, so they must match the flags.
    # The environment also reaches the child process that --reload starts.
    os.environ["AWSEARCH_HOST"], os.environ["AWSEARCH_PORT"] = host, str(port)
    get_settings.cache_clear()

    from . import runtime_file

    # uvicorn shuts down on SIGTERM and then raises it again, which would end the
    # process before the cleanup below.
    before = signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    runtime_file.write(url)
    stop = threading.Event()
    if not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(url, stop), daemon=True).start()

    import uvicorn

    try:
        uvicorn.run(
            # An import string: importing create_app() too would build the app twice.
            "advanced_web_search.api.main:app",
            host=host,
            port=port,
            reload=args.reload,
            log_level=get_settings().log_level.lower(),
            # Force-close lingering connections (the long-lived SSE research
            # stream never ends on its own) so Ctrl+C always exits promptly.
            timeout_graceful_shutdown=5,
        )
    finally:
        stop.set()
        runtime_file.remove()
        signal.signal(signal.SIGTERM, before)
    return 0


# --------------------------------------------------------------------------- #
# doctor
# --------------------------------------------------------------------------- #

def _configure_doctor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="Print the result as JSON.")


def _doctor(args: argparse.Namespace) -> int:
    from . import doctor

    return doctor.run(as_json=args.json)


# --------------------------------------------------------------------------- #
# mcp
# --------------------------------------------------------------------------- #

def _configure_mcp(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--url", help="Address of the running app, e.g. http://localhost:8787 (default: find it)")


def _mcp(args: argparse.Namespace) -> int:
    from . import mcp_server

    return mcp_server.run(args.url)


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #

DEFAULT_COMMAND = "serve"

COMMANDS: tuple[Command, ...] = (
    Command("serve", "Start the app and open it in the browser (default).",
            _configure_serve, _serve),
    Command("doctor", "Check which language models can be used, without starting the app.",
            _configure_doctor, _doctor),
    Command("mcp", "MCP server on stdin/stdout, for Claude Code, Codex or OpenCode. The app must be running.",
            _configure_mcp, _mcp),
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=f"{_TITLE} - local-first multi-agent deep-research workbench.",
        epilog=(
            f"Without a command, `{DEFAULT_COMMAND}` runs and takes its options directly: "
            f"{PROG} --port 9000 --no-browser. "
            f"Options of a command: {PROG} {DEFAULT_COMMAND} --help"
        ),
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    for command in COMMANDS:
        command.configure(
            subparsers.add_parser(command.name, help=command.help, description=command.help)
        )
    return parser


def _with_default_command(argv: Sequence[str]) -> list[str]:
    known = {command.name for command in COMMANDS} | {"-h", "--help", "--version"}
    if argv and (argv[0] in known or not argv[0].startswith("-")):
        return list(argv)  # an unknown word gets argparse's "invalid choice" error
    return [DEFAULT_COMMAND, *argv]


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # A legacy Windows code page must not crash on a path it cannot show.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    args = _build_parser().parse_args(
        _with_default_command(sys.argv[1:] if argv is None else argv)
    )
    run = {command.name: command.run for command in COMMANDS}[args.command]
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
