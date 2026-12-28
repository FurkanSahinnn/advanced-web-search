"""Request guard and security headers for the local server.

The app has no login: whoever can reach the port can start paid runs and read
saved research. Binding to 127.0.0.1 keeps other machines out, but any website
the user visits can still make THEIR browser call localhost. Two checks stop it:

  * Host allowlist: a DNS-rebinding page reaches us under its own hostname.
  * Origin / Sec-Fetch-Site on /api: other sites may not call the API, including
    GET endpoints that start work and can be triggered by a plain <img>.

Clients that are not browsers (curl, scripts, MCP) send neither Origin nor
Sec-Fetch-Site and are let through.

Both middlewares are pure ASGI: BaseHTTPMiddleware would sit between the SSE
streams and the client.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
from typing import Iterable, NamedTuple, Optional

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("advanced_web_search.security")

ALLOWED_HOSTS_ENV = "AWSEARCH_ALLOWED_HOSTS"

# The Vite dev server; it proxies /api and forwards the browser's Origin.
DEV_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")

_LOOPBACK = ("localhost", "127.0.0.1", "::1")
_WILDCARD_BINDS = ("", "0.0.0.0", "::", "*")
_AUTHORITY = re.compile(r"(\[[0-9a-f:.]+\]|[^\[\]:/@\\\s?#]+)(?::(\d{1,5}))?", re.IGNORECASE)
_DEFAULT_PORTS = {"http": 80, "https": 443}


class Authority(NamedTuple):
    host: str
    port: Optional[int]


def parse_authority(value: str) -> Optional[Authority]:
    """Parse ``host[:port]``; None when malformed (userinfo, path, spaces ...)."""
    match = _AUTHORITY.fullmatch(value)
    if match is None:
        return None
    host = match[1].strip("[]").lower().rstrip(".")
    try:
        host = str(ipaddress.ip_address(host))  # canonical spelling for IPv6
    except ValueError:
        pass
    return Authority(host, int(match[2]) if match[2] else None) if host else None


def _parse_origin(value: str) -> Optional[tuple[str, Authority]]:
    scheme, sep, rest = value.partition("://")
    authority = parse_authority(rest) if sep and scheme in _DEFAULT_PORTS else None
    return (scheme, authority) if authority else None


def parse_allowed_hosts(value: str | None) -> list[Authority]:
    """Parse the comma-separated AWSEARCH_ALLOWED_HOSTS value."""
    out: list[Authority] = []
    for raw in (value or "").split(","):
        entry = raw.strip()
        if not entry:
            continue
        # People paste the address from the browser: drop the scheme and path.
        entry = entry.partition("://")[2] or entry
        entry = entry.split("/", 1)[0]
        if entry.count(":") > 1 and not entry.startswith("["):
            entry = f"[{entry}]"  # bare IPv6
        authority = parse_authority(entry)
        if authority is None or "*" in authority.host:
            log.warning("ignoring invalid %s entry %r (use exact host names)",
                        ALLOWED_HOSTS_ENV, raw.strip())
            continue
        out.append(authority)
    return out


class AccessGuardMiddleware:
    """Reject requests with a foreign Host, and cross-site requests to /api."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        bind_host: str | None = None,
        allowed_hosts: Iterable[Authority] = (),
    ) -> None:
        self.app = app
        self._extra = tuple(allowed_hosts)
        self._hosts = {*_LOOPBACK, *(a.host for a in self._extra)}
        if bind_host and bind_host not in _WILDCARD_BINDS:
            bound = parse_authority(f"[{bind_host}]" if ":" in bind_host else bind_host)
            if bound:
                self._hosts.add(bound.host)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        reason = self._reject_reason(scope)
        if reason is None:
            await self.app(scope, receive, send)
            return
        log.warning("403 %s %r: %s", scope.get("method", "WS"), scope["path"], reason)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = (
            JSONResponse({"detail": reason}, status_code=403)
            if _is_api(scope["path"])
            else PlainTextResponse(reason + "\n", status_code=403)
        )
        await response(scope, receive, send)

    def _reject_reason(self, scope: Scope) -> Optional[str]:
        headers: dict[bytes, list[str]] = {}
        for name, value in scope["headers"]:
            if name in (b"host", b"origin", b"sec-fetch-site"):
                headers.setdefault(name, []).append(value.decode("latin-1").strip())

        hosts = headers.get(b"host", [])
        host = parse_authority(hosts[0]) if len(hosts) == 1 else None
        if host is None or host.host not in self._hosts:
            shown = ", ".join(hosts)[:100] or "(missing)"
            hint = host.host if host else "<host name>"
            port = f":{host.port}" if host and host.port else ""
            return (
                f"Host {shown!r} is not allowed. Open the app at http://localhost{port}, or, "
                f"to serve it under this name, set {ALLOWED_HOSTS_ENV}={hint} "
                "(comma separated) and restart."
            )

        if not _is_api(scope["path"]):
            return None
        if b"origin" in headers:
            origins = headers[b"origin"]
            if len(origins) == 1 and self._origin_allowed(origins[0], host):
                return None
            return (
                f"Cross-origin request from {', '.join(origins)[:100]!r} is not allowed. If the "
                f"app itself is served there, add that host[:port] to {ALLOWED_HOSTS_ENV}."
            )
        # <img>, <script>, links and form GETs send no Origin. "same-site" covers
        # other ports of the same host, i.e. a different app.
        site = {v.lower() for v in headers.get(b"sec-fetch-site", [])}
        if site - {"same-origin", "none"}:
            return "Cross-site requests to the API are not allowed."
        return None

    def _origin_allowed(self, origin: str, host: Authority) -> bool:
        if origin in DEV_ORIGINS:
            return True
        parsed = _parse_origin(origin)
        if parsed is None:  # includes "null" (sandboxed frames, file://)
            return False
        scheme, authority = parsed
        default = _DEFAULT_PORTS[scheme]
        port = authority.port or default
        # Same origin. The scheme is not compared: behind a TLS-terminating proxy
        # the browser says https while we are spoken to over http.
        if authority.host == host.host and port == (host.port or default):
            return True
        # A proxy that rewrites Host: match the configured public address.
        return any(
            authority.host == extra.host and port == (extra.port or default)
            for extra in self._extra
        )


def _is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


_DOCS_PATHS = ("/docs", "/redoc")
_FRAME_ANCESTORS = "frame-ancestors 'none'"
# 'unsafe-inline' styles: KaTeX, Mermaid, React Flow and React style attributes.
# No remote images: a report written from hostile pages could otherwise send text out
# in an image address as soon as it is opened.
_CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    _FRAME_ANCESTORS,
))


class SecurityHeadersMiddleware:
    """Add browser hardening headers to every response (never overriding a route's own)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # FastAPI's API docs pages load Swagger UI from a CDN with an inline script.
        csp = _FRAME_ANCESTORS if scope["path"].startswith(_DOCS_PATHS) else _CSP

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                # Not "no-referrer": that can turn our own requests' Origin into "null".
                headers.setdefault("Referrer-Policy", "same-origin")
                headers.setdefault("Content-Security-Policy", csp)
            await send(message)

        await self.app(scope, receive, send_with_headers)


def allowed_hosts_from_env() -> list[Authority]:
    return parse_allowed_hosts(os.getenv(ALLOWED_HOSTS_ENV))
