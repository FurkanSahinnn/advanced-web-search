"""Command dispatch, port handling and browser timing of the CLI."""

from __future__ import annotations

import http.server
import json
import socket
import threading

import pytest
import uvicorn

import advanced_web_search
from advanced_web_search import cli
from advanced_web_search.config import get_settings


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    # `serve` writes both to the environment; monkeypatch restores them.
    monkeypatch.setenv("AWSEARCH_HOST", "127.0.0.1")
    monkeypatch.setenv("AWSEARCH_PORT", "8787")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def opened(monkeypatch):
    urls: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", urls.append)
    return urls


@pytest.fixture
def served(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append({"app": app, **kw}))
    return calls


@pytest.fixture
def http_server():
    """Start a server with fixed responses: `url_port = http_server({"/path": body})`."""
    servers = []

    def start(pages: dict[str, str]) -> int:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = pages.get(self.path)
                self.send_response(200 if body is not None else 404)
                self.end_headers()
                self.wfile.write((body or "").encode())

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server.server_address[1]

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _our_pages(version="9.9.9"):
    return {
        "/api/health": json.dumps({"status": "ok", "version": version}),
        "/": "<title>Advanced Web Search</title>",
    }


@pytest.mark.parametrize("prefix", [[], ["serve"]])
def test_serve_is_the_default_command(served, prefix):
    port = cli._free_port("127.0.0.1")
    assert cli.main([*prefix, "--port", str(port), "--no-browser"]) == 0
    assert len(served) == 1
    assert (served[0]["host"], served[0]["port"]) == ("127.0.0.1", port)
    # An import string, so the app is built once and by uvicorn.
    assert served[0]["app"] == "advanced_web_search.api.main:app"


def test_flags_reach_the_settings_the_app_reads(served):
    port = cli._free_port("0.0.0.0")
    cli.main(["--host", "0.0.0.0", "--port", str(port), "--no-browser"])
    assert (get_settings().host, get_settings().port) == ("0.0.0.0", port)


def test_port_zero_picks_a_real_port(served):
    assert cli.main(["--port", "0", "--no-browser"]) == 0
    assert served[0]["port"] > 0


def test_unknown_command_and_version(served, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["bogus"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert advanced_web_search.__version__ in capsys.readouterr().out
    assert served == []


def test_new_commands_are_picked_up_from_the_registry(monkeypatch, served):
    seen = []
    doctor = cli.Command(
        "doctor", "Check the installation.",
        lambda p: p.add_argument("--json", action="store_true"),
        lambda args: seen.append(args.json) or 3,
    )
    monkeypatch.setattr(cli, "COMMANDS", (*cli.COMMANDS, doctor))
    assert cli.main(["doctor", "--json"]) == 3
    assert seen == [True]
    assert served == []


def test_running_instance_is_opened_instead(http_server, served, opened, capsys):
    port = http_server(_our_pages())
    assert cli.main(["--port", str(port)]) == 0
    assert opened == [f"http://127.0.0.1:{port}"]
    assert "already running" in capsys.readouterr().out
    assert served == []


def test_port_of_another_program_is_a_clear_error(http_server, served, opened, capsys):
    # A health endpoint alone does not make it our app.
    port = http_server({**_our_pages(), "/": "<title>Something else</title>"})
    assert cli.main(["--port", str(port)]) == 1
    err = capsys.readouterr().err
    assert f"port {port} is already used" in err
    assert "--port" in err
    assert served == opened == []


def test_browser_opens_only_after_the_server_answers(http_server, opened, monkeypatch):
    answers = iter([ConnectionRefusedError(), ConnectionRefusedError(), b"{}"])
    tries = []

    def fake_get(url, timeout):
        tries.append(url)
        assert opened == []
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(cli, "_get", fake_get)
    cli._open_when_ready("http://127.0.0.1:1", threading.Event())
    assert len(tries) == 3
    assert opened == ["http://127.0.0.1:1"]


def test_browser_stays_closed_when_the_server_stops(opened):
    stop = threading.Event()
    stop.set()
    cli._open_when_ready("http://127.0.0.1:1", stop)
    assert opened == []


@pytest.mark.parametrize(("host", "url"), [
    ("0.0.0.0", "http://localhost:1"),
    ("::", "http://localhost:1"),
    ("::1", "http://[::1]:1"),
    ("192.168.1.5", "http://192.168.1.5:1"),
])
def test_base_url(host, url):
    assert cli._base_url(host, 1) == url


def test_bind_error_reports_a_busy_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        assert cli._bind_error("127.0.0.1", sock.getsockname()[1]) is not None
