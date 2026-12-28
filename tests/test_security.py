"""Request guard, static-file containment, security headers, SSRF guard, link checks.

Everything runs offline: DNS is faked, and the only sockets are loopback servers
started here.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import gzip
import hashlib
import re
import socket
import ssl
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from advanced_web_search.api import main as api_main
from advanced_web_search.api.security import (
    AccessGuardMiddleware,
    SecurityHeadersMiddleware,
    parse_allowed_hosts,
)
from advanced_web_search.utils import http, ssrf

# conftest's autouse fixture replaces these on the module; keep the real ones.
fetch_text = http.fetch_text
fetch_bytes = http.fetch_bytes
check_url_alive = http.check_url_alive

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_IP = "93.184.215.14"


# --------------------------------------------------------------------------- #
# ASGI helper: sends the raw path untouched, which HTTP clients would normalise
# --------------------------------------------------------------------------- #

async def call(app, path="/", *, method="GET", host="localhost:8787", headers=None):
    raw = [(b"host", host.encode())] if host is not None else []
    raw += [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
        "query_string": b"", "root_path": "", "headers": raw,
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8787),
    }
    sent = []

    requested = False

    async def receive():
        nonlocal requested
        if requested:  # the client stays connected
            await asyncio.Event().wait()
        requested = True
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    start = sent[0]
    body = b"".join(m.get("body", b"") for m in sent[1:])
    return start["status"], {k.decode().lower(): v.decode() for k, v in start["headers"]}, body


async def _ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


async def guard_status(path="/api/x", *, allowed="", bind_host=None, **kw):
    app = AccessGuardMiddleware(
        _ok_app, bind_host=bind_host, allowed_hosts=parse_allowed_hosts(allowed)
    )
    return (await call(app, path, **kw))[0]


# --------------------------------------------------------------------------- #
# SPA fallback
# --------------------------------------------------------------------------- #

@pytest.fixture
def spa(tmp_path, monkeypatch):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("INDEX")
    (web / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("SECRET")
    (tmp_path / "web-private").mkdir()
    (tmp_path / "web-private" / "secret.txt").write_text("SECRET")
    monkeypatch.setattr(api_main, "WEB_DIR", web)
    return web


async def test_spa_fallback_serves_files_and_client_routes(spa):
    app = api_main.create_app()
    assert (await call(app, "/favicon.svg"))[2] == b"<svg/>"
    for path in ("/", "/research/12", "/repos/a:b"):
        status, _, body = await call(app, path)
        assert (status, body) == (200, b"INDEX"), path
    assert (await call(app, "/api/nope"))[0] == 404


async def test_spa_fallback_never_leaves_web_dir(spa):
    app = api_main.create_app()
    secret = spa.parent / "secret.txt"
    for path in (
        f"/{secret}",  # what `GET //abs/path` and `/%2Fabs%2Fpath` arrive as
        "/../secret.txt",
        "/x/../../secret.txt",
        "/../web-private/secret.txt",
        "/assets/../../secret.txt",
        "/..\\secret.txt",
        "/a\0b",
    ):
        _, _, body = await call(app, path)
        assert b"SECRET" not in body, path


async def test_spa_fallback_refuses_symlink_out_of_web_dir(spa):
    try:
        (spa / "link.txt").symlink_to(spa.parent / "secret.txt")
        (spa / "inside.svg").symlink_to(spa / "favicon.svg")
    except OSError:
        pytest.skip("symlinks not available")
    app = api_main.create_app()
    assert (await call(app, "/link.txt"))[0] == 404
    assert (await call(app, "/inside.svg"))[2] == b"<svg/>"


# --------------------------------------------------------------------------- #
# Host / Origin guard
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("host", [
    "localhost", "localhost:8787", "LOCALHOST:9000", "127.0.0.1:8787", "[::1]:8787",
    "[0:0:0:0:0:0:0:1]", "localhost.",
])
async def test_loopback_hosts_allowed(host):
    assert await guard_status("/", host=host) == 200


@pytest.mark.parametrize("host", [
    None, "", "evil.com", "localhost.evil.com:8787", "localhost@evil.com", "evil.com#localhost",
    "testserver", "192.168.1.5:8787", "0.0.0.0:8787", "127.0.0.1.nip.io",
])
async def test_other_hosts_rejected(host):
    assert await guard_status("/", host=host) == 403
    assert await guard_status("/api/x", host=host) == 403


async def test_duplicate_host_header_rejected():
    assert await guard_status(headers={"Host": "evil.com"}) == 403


async def test_configured_and_bound_hosts():
    allowed = "nas.lan, https://research.example.com/ ,fd00::5,*"
    for host in ("nas.lan:8787", "research.example.com", "[fd00::5]:8787"):
        assert await guard_status(host=host, allowed=allowed) == 200
    assert await guard_status(host="evil.com", allowed=allowed) == 403
    assert await guard_status(host="192.168.1.5:8787", bind_host="192.168.1.5") == 200
    assert await guard_status(host="0.0.0.0:8787", bind_host="0.0.0.0") == 403


async def test_host_rejection_says_what_to_do():
    app = AccessGuardMiddleware(_ok_app)
    _, _, body = await call(app, "/api/x", host="nas.lan:8787")
    assert b"AWSEARCH_ALLOWED_HOSTS=nas.lan" in body and b"http://localhost:8787" in body


@pytest.mark.parametrize(("origin", "expected"), [
    ("http://localhost:8787", 200),
    ("http://localhost:5173", 200),   # Vite dev server
    ("http://127.0.0.1:5173", 200),
    ("http://localhost:3000", 403),   # another app on this machine
    ("http://127.0.0.1:8787", 403),   # not the origin this Host belongs to
    ("https://evil.com", 403),
    ("http://localhost:8787.evil.com", 403),
    ("null", 403),
    ("", 403),
])
async def test_origin_check(origin, expected):
    for method in ("GET", "POST", "OPTIONS"):
        assert await guard_status(method=method, headers={"Origin": origin}) == expected


async def test_origin_behind_reverse_proxy():
    origin = {"Origin": "https://research.example.com"}
    allowed = "research.example.com"
    # Host preserved, TLS terminated in front of us; then Host rewritten.
    assert await guard_status(host="research.example.com", allowed=allowed, headers=origin) == 200
    assert await guard_status(host="127.0.0.1:8787", allowed=allowed, headers=origin) == 200
    other_port = {"Origin": "https://research.example.com:9443"}
    assert await guard_status(host="127.0.0.1:8787", allowed=allowed, headers=other_port) == 403
    assert await guard_status(
        host="127.0.0.1:8787", allowed="research.example.com:9443", headers=other_port) == 200


@pytest.mark.parametrize(("site", "expected"), [
    ("same-origin", 200), ("none", 200), ("cross-site", 403), ("same-site", 403),
])
async def test_sec_fetch_site_blocks_img_triggered_get(site, expected):
    headers = {"Sec-Fetch-Site": site}
    assert await guard_status("/api/runs/1/stream", headers=headers) == expected
    # Following a link from another site to a page of the app stays possible.
    assert await guard_status("/research/1", headers=headers) == 200


async def test_non_browser_clients_pass():
    assert await guard_status(method="POST") == 200


async def test_real_app_is_guarded(fresh_env):
    app = api_main.create_app()
    assert (await call(app, "/api/health"))[0] == 200
    assert (await call(app, "/api/health", host="evil.com"))[0] == 403
    evil = {"Origin": "https://evil.com"}
    assert (await call(app, "/api/projects", method="POST", headers=evil))[0] == 403


async def test_middlewares_do_not_buffer_streams():
    release = asyncio.Event()

    async def stream_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"first", "more_body": True})
        await release.wait()
        await send({"type": "http.response.body", "body": b"last"})

    app = SecurityHeadersMiddleware(AccessGuardMiddleware(stream_app))
    got: asyncio.Queue = asyncio.Queue()
    scope = {
        "type": "http", "method": "GET", "path": "/api/s", "headers": [(b"host", b"localhost")],
    }
    task = asyncio.create_task(app(scope, None, got.put))
    await asyncio.wait_for(got.get(), 1)
    assert (await asyncio.wait_for(got.get(), 1))["body"] == b"first"
    assert not task.done()
    release.set()
    await task


async def test_security_headers(spa):
    app = api_main.create_app()
    for kwargs in ({}, {"path": "/api/health"}, {"host": "evil.com"}):
        _, headers, _ = await call(app, **kwargs)
        assert headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert headers["referrer-policy"] == "same-origin"
    # Swagger UI needs its CDN: framing protection only.
    _, headers, _ = await call(app, "/docs")
    assert headers["content-security-policy"] == "frame-ancestors 'none'"


async def test_lifespan_order(monkeypatch, fresh_env):
    """Runs are repaired once the database is there, and stopped before it is needed no more."""
    calls = []

    def record(name):
        async def _call():
            calls.append(name)
        return _call

    monkeypatch.setattr(api_main.database, "init_db", lambda: calls.append("init"))
    monkeypatch.setattr(api_main.runner, "recover", record("recover"))
    monkeypatch.setattr(api_main.repo_runner, "recover", record("recover repo"))
    monkeypatch.setattr(api_main.builder, "reset", record("close graph"))
    monkeypatch.setattr(api_main.http, "close_client", record("close http"))
    real_shutdown = api_main.manager.shutdown

    async def shutdown():
        calls.append("stop runs")
        await real_shutdown()

    monkeypatch.setattr(api_main.manager, "shutdown", shutdown)
    app = api_main.create_app()
    async with app.router.lifespan_context(app):
        assert calls == ["init", "recover", "recover repo"]
    assert calls[3:] == ["stop runs", "close graph", "close http"]


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.user.yml"])
def test_compose_publishes_on_loopback_only(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    ports = re.findall(r'^\s*- "([\d.:]+:\d+)"', text, flags=re.MULTILINE)
    assert ports and all(p.startswith("127.0.0.1:") for p in ports), ports


# --------------------------------------------------------------------------- #
# SSRF guard
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://127.1/", "http://0x7f.0.0.1/", "http://0177.0.0.1/",
    "http://2130706433/", "http://0.0.0.0/", "http://10.0.0.1/", "http://172.16.0.1/",
    "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data", "http://100.64.0.1/",
    "http://224.0.0.1/", "http://240.0.0.1/", "http://[::1]/", "http://[::]/",
    "http://[fe80::1]/", "http://[fd00::1]/", "http://[fec0::1]/", "http://[ff0e::1]/",
    "http://[::ffff:127.0.0.1]/", "http://[::ffff:a00:1]/", "http://[64:ff9b::7f00:1]/",
    "http://[2002:7f00:1::]/", "http://localhost/", "http://localhost./", "http://a.localhost/",
    "http://nas.local/", "http://metadata.google.internal/", "http://intranet/",
    "http://user@127.0.0.1/", "ftp://example.com/", "file:///etc/passwd", "", "http://[bad/",
])
def test_unsafe_urls(url):
    assert ssrf.is_safe_url(url) is False


@pytest.mark.parametrize("url", [
    "https://example.com/a?b=c", "http://example.com:8080/", "http://8.8.8.8/",
    "http://[2606:4700:4700::1111]/", "https://bücher.example/", "http://a.1e100.net/",
])
def test_safe_urls(url):
    assert ssrf.is_safe_url(url) is True


class Dns:
    """Fake resolver: name -> list of IPs, an exception, or a list of successive answers."""

    def __init__(self, monkeypatch):
        self.names: dict = {}
        self.lookups: list[str] = []
        real = socket.getaddrinfo

        def fake(host, port, *args, **kwargs):
            name = host.decode() if isinstance(host, bytes) else host
            try:
                socket.inet_pton(socket.AF_INET6 if ":" in name else socket.AF_INET, name)
            except OSError:
                pass
            else:
                return real(host, port, *args, **kwargs)
            self.lookups.append(name)
            answer = self.names.get(name, socket.gaierror(socket.EAI_NONAME, "unknown name"))
            if isinstance(answer, Exception):
                raise answer
            if answer and isinstance(answer[0], list):
                answer = answer.pop(0) if len(answer) > 1 else answer[0]
            return [
                (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 (ip, port))
                for ip in answer
            ]

        monkeypatch.setattr(socket, "getaddrinfo", fake)


@pytest.fixture
def dns(monkeypatch):
    for key in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.upper(), raising=False)
    # macOS / Windows also read system-wide proxy settings.
    monkeypatch.setattr(ssrf, "getproxies", ssrf.getproxies.__globals__["getproxies_environment"])

    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda _delay, *a: real_sleep(0, *a))  # retry backoff
    return Dns(monkeypatch)


@pytest.fixture
async def web(dns):
    """The guarded client with its network replaced: `web.handler` answers, `web.sent` records."""

    class Web:
        def __init__(self):
            self.sent: list[httpx.Request] = []
            self.handler = lambda request: httpx.Response(200, text="hello")

        def __call__(self, request):
            self.sent.append(request)
            return self.handler(request)

    await http.close_client()
    fake = Web()
    client = await http.get_public_client()
    client._transport._direct = httpx.MockTransport(fake)
    yield fake
    await http.close_client()


async def test_connects_to_the_vetted_ip_with_original_host(dns, web):
    # A rebinding server answers "public" first and "loopback" afterwards.
    dns.names["rebind.example.com"] = [[PUBLIC_IP], ["127.0.0.1"]]
    assert await fetch_text("https://rebind.example.com:8443/p?q=1") == "hello"
    (request,) = web.sent
    assert str(request.url) == f"https://{PUBLIC_IP}:8443/p?q=1"
    assert request.headers["host"] == "rebind.example.com:8443"
    assert request.extensions["sni_hostname"] == "rebind.example.com"
    assert dns.lookups == ["rebind.example.com"]


@pytest.mark.parametrize("ips", [
    ["127.0.0.1"], ["100.64.0.1"], [PUBLIC_IP, "10.0.0.7"], ["::ffff:192.168.0.1"], ["::1"],
])
async def test_names_resolving_to_internal_addresses_are_refused(dns, web, ips):
    dns.names["127.0.0.1.nip.io"] = ips
    assert await fetch_text("http://127.0.0.1.nip.io/") is None
    assert await fetch_bytes("http://127.0.0.1.nip.io/") is None
    assert await http.check_link("http://127.0.0.1.nip.io/") == "unknown"
    assert web.sent == []


@pytest.mark.parametrize("target", [
    "http://127.0.0.1:11434/api/tags", "http://169.254.169.254/", "http://127.1/",
    "http://localhost:8787/", "http://inner.example.com/",
])
async def test_redirects_to_internal_addresses_are_refused(dns, web, target):
    dns.names["example.com"] = [PUBLIC_IP]
    dns.names["inner.example.com"] = ["10.0.0.1"]
    web.handler = lambda request: httpx.Response(302, headers={"location": target})
    assert await fetch_text("http://example.com/") is None
    assert await fetch_bytes("http://example.com/") is None
    assert {r.headers["host"] for r in web.sent} == {"example.com"}


async def test_public_redirects_are_followed(dns, web):
    dns.names["example.com"] = [PUBLIC_IP]
    dns.names["www.example.com"] = ["2606:4700:4700::1111", PUBLIC_IP]

    def handler(request):
        if request.headers["host"] == "example.com":
            return httpx.Response(301, headers={"location": "https://www.example.com/x"})
        return httpx.Response(200, text="final")

    web.handler = handler
    assert await fetch_text("http://example.com/") == "final"
    assert web.sent[-1].url.host == PUBLIC_IP  # IPv4 is tried first


async def test_falls_back_to_the_next_address(dns, web):
    dns.names["example.com"] = [PUBLIC_IP, "2606:4700:4700::1111"]

    def handler(request):
        if request.url.host == PUBLIC_IP:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, text="v6")

    web.handler = handler
    assert await fetch_text("http://example.com/") == "v6"


async def test_proxy_is_used_but_internal_names_stay_blocked(dns, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "127.0.0.1:3128")  # no scheme, as some tools write it
    monkeypatch.setenv("NO_PROXY", "direct.example.com")
    transport = ssrf.PublicOnlyTransport()
    proxied, direct = [], []
    transport._direct = httpx.MockTransport(lambda r: direct.append(r) or httpx.Response(200))
    transport._proxied["http://127.0.0.1:3128"] = httpx.MockTransport(
        lambda r: proxied.append(r) or httpx.Response(200))
    dns.names["direct.example.com"] = [PUBLIC_IP]
    dns.names["inner.example.com"] = ["10.0.0.1"]
    async with httpx.AsyncClient(transport=transport) as client:
        await client.get("https://only-the-proxy-resolves-this.example.com/")
        assert proxied[0].url.host == "only-the-proxy-resolves-this.example.com"
        await client.get("https://direct.example.com/")
        assert len(proxied) == 1 and direct[0].url.host == PUBLIC_IP
        for url in ("https://inner.example.com/", "https://127.0.0.1/"):
            with pytest.raises(ssrf.BlockedURLError):
                await client.get(url)
        assert len(proxied) == 1


def _self_signed(tmp_path: Path, name: str) -> Path:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
        .public_key(key.public_key()).serial_number(1)
        .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    pem = tmp_path / f"{name}.pem"
    pem.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption())
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    return pem


async def _serve(handler, **kwargs):
    server = await asyncio.start_server(handler, "127.0.0.1", 0, **kwargs)
    return server, server.sockets[0].getsockname()[1]


async def test_tls_is_verified_against_the_hostname_not_the_ip(dns, monkeypatch, tmp_path):
    pem = _self_signed(tmp_path, "good.example.com")
    monkeypatch.setenv("SSL_CERT_FILE", str(pem))
    monkeypatch.setattr(ssrf, "is_public_ip", lambda ip: True)  # the test server is on loopback
    dns.names["good.example.com"] = dns.names["other.example.com"] = ["127.0.0.1"]
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    seen = []
    context.sni_callback = lambda sock, name, ctx: seen.append(name)

    async def handler(reader, writer):
        seen.append((await reader.readuntil(b"\r\n\r\n")).decode().lower())
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()  # keep-alive: closing is up to the client

    server, port = await _serve(handler, ssl=context)
    async with server, httpx.AsyncClient(transport=ssrf.PublicOnlyTransport()) as client:
        assert (await client.get(f"https://good.example.com:{port}/")).text == "ok"
        assert seen[0] == "good.example.com"
        assert f"host: good.example.com:{port}" in seen[1]
        # Same IP and port, other name: must not ride on the verified connection.
        with pytest.raises(httpx.ConnectError):
            await client.get(f"https://other.example.com:{port}/")


async def test_configured_local_endpoints_still_work(dns):
    """Ollama and a self-hosted SearXNG are reached through the unguarded client."""
    async def handler(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 8\r\nConnection: close\r\n\r\n{"a": 1}')
        await writer.drain()
        writer.close()

    await http.close_client()
    server, port = await _serve(handler)
    async with server:
        url = f"http://127.0.0.1:{port}/search"
        assert await http.fetch_json(url, cache_ttl=0) == {"a": 1}
        assert (await http.fetch_json_meta(url))[:2] == ({"a": 1}, 200)
        assert await fetch_text(url) is None
    await http.close_client()


async def test_response_size_limits(dns, web, monkeypatch):
    dns.names["example.com"] = [PUBLIC_IP]
    web.handler = lambda request: httpx.Response(200, content=b"x" * 1000)
    assert await fetch_text("http://example.com/", max_bytes=100) == "x" * 100
    assert await fetch_bytes("http://example.com/", max_bytes=100) is None
    assert await fetch_bytes("http://example.com/", max_bytes=1000) == b"x" * 1000


async def test_fetch_text_honours_charset(dns, web):
    dns.names["example.com"] = [PUBLIC_IP]
    web.handler = lambda request: httpx.Response(
        200, content="ığüş".encode("iso-8859-9"),
        headers={"content-type": "text/html; charset=iso-8859-9"})
    assert await fetch_text("http://example.com/") == "ığüş"


# --------------------------------------------------------------------------- #
# Link liveness
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(("status", "expected"), [
    (200, "alive"), (204, "alive"), (404, "dead"), (410, "dead"), (400, "unknown"),
    (401, "unknown"), (403, "unknown"), (405, "unknown"), (429, "unknown"), (500, "unknown"),
    (503, "unknown"),
])
async def test_check_link_by_status(dns, web, status, expected):
    dns.names["example.com"] = [PUBLIC_IP]
    web.handler = lambda request: httpx.Response(status)
    assert await http.check_link("http://example.com/") == expected
    assert await check_url_alive("http://example.com/") == (expected != "dead", status)


@pytest.mark.parametrize("head", [404, 405, httpx.RemoteProtocolError("dropped")])
async def test_get_overrules_a_failed_head(dns, web, head):
    dns.names["example.com"] = [PUBLIC_IP]

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200)
        if isinstance(head, Exception):
            raise head
        return httpx.Response(head)

    web.handler = handler
    assert await http.check_link("http://example.com/") == "alive"


async def test_check_link_without_a_response(dns, web):
    def timeout(request):
        raise httpx.ReadTimeout("slow")

    web.handler = timeout
    dns.names["slow.example.com"] = [PUBLIC_IP]
    dns.names["flaky.example.com"] = socket.gaierror(socket.EAI_AGAIN, "try again")
    assert await http.check_link("http://slow.example.com/") == "unknown"
    assert await http.check_link("http://flaky.example.com/") == "unknown"
    assert await http.check_link("http://gone.example.com/") == "dead"
    assert await http.check_link("http://localhost/") == "dead"
    assert await check_url_alive("http://slow.example.com/") == (True, 0)
    assert await check_url_alive("http://gone.example.com/") == (False, 0)


@pytest.mark.parametrize("encoding", ["gzip, gzip", "zstd", "br"])
async def test_a_page_cannot_expand_to_gigabytes(dns, web, encoding):
    """2.6 KB of nested gzip took 3 GB of memory: a chunk is unpacked before it is counted."""
    dns.names["example.com"] = [PUBLIC_IP]
    body = gzip.compress(gzip.compress(b"a" * 1000))
    unpacked = []

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            unpacked.append(True)
            yield body

    web.handler = lambda request: httpx.Response(
        200, headers={"content-encoding": encoding}, stream=Body())
    assert await fetch_text("http://example.com/", retries=1) is None
    assert await fetch_bytes("http://example.com/", retries=1) is None
    assert unpacked == []
    assert web.sent[0].headers["accept-encoding"] == "gzip, deflate"


async def test_an_ordinary_compressed_page_is_read(dns, web):
    dns.names["example.com"] = [PUBLIC_IP]
    web.handler = lambda request: httpx.Response(
        200, headers={"content-encoding": "GZIP"}, content=gzip.compress(b"hello"))
    assert await fetch_text("http://example.com/") == "hello"


def test_the_print_page_may_run_its_own_script_only(fresh_env):
    with TestClient(api_main.create_app()) as client:
        page = client.get("/api/runs/1/export?format=html&print=true")
    (script,) = re.findall(r"<script>(.*?)</script>", page.text, re.S)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = page.headers["content-security-policy"]
    assert f"script-src 'sha256-{digest}';" in policy and "default-src 'none'" in policy
    assert "print()" in script


def test_pages_cannot_load_remote_images(fresh_env):
    """A report written from hostile pages must not send text out in an image address."""
    with TestClient(api_main.create_app()) as client:
        policy = client.get("/api/health").headers["content-security-policy"]
        root = client.get("/").headers["content-security-policy"]
    for csp in (policy, root):
        if "img-src" in csp:
            assert "img-src 'self' data: blob:;" in csp
    assert "img-src" in root
