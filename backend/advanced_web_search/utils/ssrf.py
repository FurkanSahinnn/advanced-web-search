"""
SSRF guard for URLs we did not choose ourselves (search results, citations,
README links ...). Two layers:

  * :func:`is_safe_url` is a cheap, DNS-free check of the URL text.
  * :class:`PublicOnlyTransport` is the enforcement point. httpx calls the
    transport once per hop, so every redirect target is checked as well. It
    resolves the name itself, refuses it when ANY resolved address is not
    public, and then connects to the exact address it vetted. The name is not
    looked up a second time, so a DNS answer that changes between "check" and
    "connect" (rebinding) has no effect. ``Host`` and TLS SNI / certificate
    verification still use the original hostname.

Proxies: when HTTP(S)_PROXY / ALL_PROXY applies to a URL, the proxy resolves the
name and opens the connection, so we cannot pin the address. What still holds:
the URL-text check on every hop, and a refusal when the name resolves to a
non-public address on THIS machine. What does not: protection against a name
that only the proxy resolves to an internal address, or against rebinding. The
proxy's own egress rules are the boundary there.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Union
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass_environment

import httpx

log = logging.getLogger("advanced_web_search.ssrf")

IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]

_BLOCKED_HOSTNAMES = {"localhost", "ip6-localhost", "ip6-loopback"}
_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Libc accepts "127.1", "0x7f.1" or "0177.0.0.1" as IPv4. A host whose last label
# is numeric is therefore an address, never a DNS name.
_NUMERIC_LABEL = re.compile(r"(\d+|0x[0-9a-f]*)", re.IGNORECASE)

_MAX_CONNECT_ATTEMPTS = 3
_DNS_TIMEOUT = 10.0
_PROXIED_DNS_TIMEOUT = 2.0
# getaddrinfo cannot be cancelled; its own pool keeps a stalled resolver from
# starving asyncio's default executor, which the database layer relies on.
_dns_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="dns")

_PERMANENT_DNS_ERRORS = {
    getattr(socket, name)
    for name in ("EAI_NONAME", "EAI_NODATA")
    if hasattr(socket, name)
}


class BlockedURLError(httpx.ConnectError):
    """The URL points (or resolves) to something that is not public."""


class NameResolutionError(httpx.ConnectError):
    """DNS lookup failed. ``permanent`` means the name does not exist."""

    def __init__(self, message: str, *, permanent: bool, request=None) -> None:
        super().__init__(message, request=request)
        self.permanent = permanent


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> list[ipaddress.IPv4Address]:
    """IPv4 addresses a translation/tunnel IPv6 address actually leads to."""
    if ip.ipv4_mapped is not None:
        return [ip.ipv4_mapped]
    if ip in _NAT64:
        return [ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)]
    if ip.sixtofour is not None:
        return [ip.sixtofour]
    if ip.teredo is not None:
        return list(ip.teredo)
    return []


def is_public_ip(ip: IPAddress) -> bool:
    """True only for globally routable unicast addresses.

    ``is_global`` already excludes private, loopback, link-local, CGNAT
    (100.64/10), documentation and unspecified ranges.
    """
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = _embedded_ipv4(ip)
        if embedded:
            return all(is_public_ip(v4) for v4 in embedded)
        if ip.is_site_local:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def _parse_ip(host: str) -> Optional[IPAddress]:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def is_safe_host(host: str) -> bool:
    """DNS-free check of a hostname or IP literal (without brackets or port)."""
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        return False
    ip = _parse_ip(host)
    if ip is not None:
        return is_public_ip(ip)
    if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_SUFFIXES):
        return False
    # Single-label names are intranet-style names.
    if "." not in host:
        return False
    return _NUMERIC_LABEL.fullmatch(host.rsplit(".", 1)[1]) is None


def is_safe_url(url: str) -> bool:
    """Return True only for http(s) URLs whose host looks public.

    Does no DNS, so a name such as ``127.0.0.1.nip.io`` passes here; it is
    refused by :class:`PublicOnlyTransport` when it is fetched. Never use this
    alone to decide that a request may be sent.
    """
    try:
        parts = urlsplit((url or "").strip())
        host = parts.hostname or ""
    except Exception:
        return False
    return parts.scheme.lower() in ("http", "https") and is_safe_host(host)


async def _resolve(host: str, port: int, *, timeout: float) -> list[IPAddress]:
    literal = _parse_ip(host)
    if literal is not None:
        return [literal]
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.run_in_executor(
                _dns_pool, lambda: socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ),
            timeout,
        )
    except socket.gaierror as exc:
        raise NameResolutionError(
            f"cannot resolve {host}: {exc}", permanent=exc.errno in _PERMANENT_DNS_ERRORS
        ) from exc
    except UnicodeError as exc:  # not encodable as a DNS name
        raise NameResolutionError(f"cannot resolve {host}: {exc}", permanent=True) from exc
    except TimeoutError as exc:
        raise NameResolutionError(f"DNS timeout for {host}", permanent=False) from exc

    ips = list(dict.fromkeys(ipaddress.ip_address(info[4][0]) for info in infos))
    if not ips:
        raise NameResolutionError(f"no address for {host}", permanent=True)
    # IPv4 first: we try addresses one after the other (no happy eyeballs), and a
    # silently broken IPv6 route would cost a full connect timeout.
    return sorted(ips, key=lambda ip: ip.version)


def _env_proxies() -> dict[str, str]:
    """Proxy settings from the environment (or the OS), as httpx itself reads them."""
    out = {}
    for key, value in getproxies().items():
        if key in ("http", "https", "all") and value and "://" not in value:
            value = f"http://{value}"
        out[key] = value
    return out


class PublicOnlyTransport(httpx.AsyncBaseTransport):
    """httpx transport that only talks to public addresses (see module docstring)."""

    def __init__(self, *, max_connections: int = 24) -> None:
        self._proxies = _env_proxies()
        # We put the vetted IP into the URL, so the pool keys connections by IP.
        # Reusing one for another site on the same IP (any CDN) would send it over
        # TLS that was verified for the first site: never keep connections alive.
        self._direct: httpx.AsyncBaseTransport = httpx.AsyncHTTPTransport(
            limits=httpx.Limits(max_connections=max_connections, max_keepalive_connections=0)
        )
        self._proxied: dict[str, httpx.AsyncBaseTransport] = {}
        self._max_connections = max_connections

    def _proxy_for(self, scheme: str, host: str, port: int) -> Optional[str]:
        proxy = self._proxies.get(scheme) or self._proxies.get("all")
        if not proxy:
            return None
        if self._proxies.get("no") and proxy_bypass_environment(f"{host}:{port}", self._proxies):
            return None
        return proxy

    def _proxy_transport(self, proxy: str) -> httpx.AsyncBaseTransport:
        if proxy not in self._proxied:
            self._proxied[proxy] = httpx.AsyncHTTPTransport(
                proxy=proxy, limits=httpx.Limits(max_connections=self._max_connections)
            )
        return self._proxied[proxy]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        host = url.raw_host.decode("ascii")
        if url.scheme not in ("http", "https") or not is_safe_host(host):
            raise self._blocked(host, request)
        port = url.port or (443 if url.scheme == "https" else 80)

        proxy = self._proxy_for(url.scheme, host, port)
        if proxy:
            try:
                ips = await _resolve(host, port, timeout=_PROXIED_DNS_TIMEOUT)
            except NameResolutionError:
                ips = []  # normal behind a proxy: only the proxy can resolve names
            if not all(is_public_ip(ip) for ip in ips):
                raise self._blocked(host, request)
            return await self._proxy_transport(proxy).handle_async_request(request)

        ips = await _resolve(host, port, timeout=_DNS_TIMEOUT)
        if not all(is_public_ip(ip) for ip in ips):
            raise self._blocked(host, request)

        error: Optional[Exception] = None
        for ip in ips[:_MAX_CONNECT_ATTEMPTS]:
            pinned = httpx.Request(
                request.method,
                url.copy_with(host=str(ip)),
                headers=request.headers,  # carries the original Host header
                stream=request.stream,
                extensions={**request.extensions, "sni_hostname": host},
            )
            try:
                return await self._direct.handle_async_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                error = exc
        assert error is not None
        raise error

    @staticmethod
    def _blocked(host: str, request: httpx.Request) -> BlockedURLError:
        log.info("refused to fetch non-public host %r", host)
        return BlockedURLError(f"{host} is not a public address", request=request)

    async def aclose(self) -> None:
        for transport in (self._direct, *self._proxied.values()):
            await transport.aclose()
