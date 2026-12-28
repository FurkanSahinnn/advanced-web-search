"""
Shared async HTTP client with a polite User-Agent, retries, on-disk caching
for GET requests, and global concurrency limiting. Every source provider and
the verifier use this so we are a good API citizen (polite pool, backoff) and
avoid re-fetching the same URL repeatedly within a run.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any, Literal, Optional

import httpx

from .. import __version__
from ..config import get_settings
from .ssrf import BlockedURLError, NameResolutionError, PublicOnlyTransport, is_safe_url

_USER_AGENT = f"AdvancedWebSearch/{__version__} (+https://github.com/; research workbench)"
_client: httpx.AsyncClient | None = None
_public_client: httpx.AsyncClient | None = None
_sem = asyncio.Semaphore(12)

# Caps on what we buffer in memory, counted after decompression.
_MAX_JSON_BYTES = 32_000_000
_MAX_TEXT_BYTES = 5_000_000
_TOTAL_TIMEOUT = 60.0

LinkState = Literal["alive", "dead", "unknown"]


def _contact() -> str:
    return get_settings().contact_email or "advanced-web-search@localhost"


def _headers() -> dict[str, str]:
    return {"User-Agent": user_agent(), "Accept-Encoding": "gzip, deflate"}


def user_agent() -> str:
    return f"{_USER_AGENT} mailto:{_contact()}"


async def get_client() -> httpx.AsyncClient:
    """Client for endpoints WE configure: provider APIs, Ollama, SearXNG.

    It may talk to localhost and private addresses. Anything that comes out of a
    search result or a page must go through :func:`get_public_client`.
    """
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            headers=_headers(),
            timeout=httpx.Timeout(25.0, connect=10.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=24, max_keepalive_connections=12),
        )
    return _client


async def get_public_client() -> httpx.AsyncClient:
    """Client for untrusted URLs: public addresses only, on every redirect hop."""
    global _public_client
    if _public_client is None or _public_client.is_closed:
        _public_client = httpx.AsyncClient(
            headers=_headers(),
            timeout=httpx.Timeout(25.0, connect=10.0),
            follow_redirects=True,
            max_redirects=10,
            transport=PublicOnlyTransport(),
            trust_env=False,  # the transport handles proxies itself
        )
    return _public_client


async def close_client() -> None:
    global _client, _public_client
    clients = (_client, _public_client)
    _client = _public_client = None
    for client in clients:
        if client is not None and not client.is_closed:
            await client.aclose()


async def _read_capped(
    resp: httpx.Response,
    max_bytes: int,
    *,
    truncate: bool = False,
    total_timeout: float = _TOTAL_TIMEOUT,
) -> Optional[bytes]:
    """Read a streamed body. Past ``max_bytes``: cut it if ``truncate``, else None.

    ``total_timeout`` is a WALL-CLOCK cap: httpx's read timeout is per chunk, so
    a server that drips bytes could otherwise hold the connection open for ever.

    A chunk is decompressed as a whole before we can count it. One layer of gzip grows
    64 KB to 64 MB at most; layers on top of each other and zstd turn a few KB into
    gigabytes. We do not ask for those, so a server that sends them is up to no good.
    """
    encodings = [e.lower() for e in resp.headers.get_list("content-encoding", split_commas=True) if e]
    if len(encodings) > 1 or not {"gzip", "deflate", "identity"}.issuperset(encodings):
        return None
    buf = bytearray()
    start = time.monotonic()
    async for chunk in resp.aiter_bytes():
        buf.extend(chunk)
        if len(buf) > max_bytes:
            return bytes(buf[:max_bytes]) if truncate else None
        if time.monotonic() - start > total_timeout:
            return None
    return bytes(buf)


def _cache_file(key: str):
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    return get_settings().http_cache_path / f"{h}.json"


async def fetch_json(
    url: str,
    *,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    cache_ttl: int = 86_400,
    retries: int = 3,
) -> Optional[Any]:
    """GET a JSON endpoint with disk caching + exponential backoff. Returns None on failure."""
    cache_key = url + "?" + json.dumps(params or {}, sort_keys=True)
    cf = _cache_file(cache_key)
    if cache_ttl > 0 and cf.exists() and (time.time() - cf.stat().st_mtime) < cache_ttl:
        try:
            return json.loads(cf.read_text(encoding="utf-8"))
        except Exception:
            pass

    client = await get_client()
    delay = 1.0
    for attempt in range(retries):
        try:
            async with _sem, client.stream("GET", url, params=params, headers=headers) as resp:
                resp.raise_for_status()
                body = await _read_capped(resp, _MAX_JSON_BYTES)
            if body is None:
                return None
            data = json.loads(body)
            try:
                cf.write_text(json.dumps(data), encoding="utf-8")
            except Exception:
                pass
            return data
        except Exception:
            if attempt == retries - 1:
                return None
            await asyncio.sleep(delay)
            delay *= 2
    return None


async def fetch_json_meta(
    url: str,
    *,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    cache_ttl: int = 0,
    retries: int = 2,
) -> tuple[Optional[Any], int, dict]:
    """GET JSON, returning ``(data, status_code, response_headers)``.

    Like :func:`fetch_json` but surfaces the status + (lower-cased) response
    headers that rate-limit-aware callers (the GitHub client) need — plain
    ``fetch_json`` discards them. Still goes through the shared client + global
    semaphore + on-disk cache. A cache hit returns ``(data, 200, {})`` (no live
    headers, since no request was made — the caller treats missing rate-limit
    headers as "unknown, proceed"). Retries only on 429/5xx (transient); a hard
    4xx (e.g. 403 rate-limit exhausted, 404) returns immediately with the status
    + headers so the caller can inspect ``X-RateLimit-*``. Never raises: returns
    ``(None, status_or_0, headers_or_{})`` on failure.
    """
    cache_key = "meta:" + url + "?" + json.dumps(params or {}, sort_keys=True)
    cf = _cache_file(cache_key)
    if cache_ttl > 0 and cf.exists() and (time.time() - cf.stat().st_mtime) < cache_ttl:
        try:
            return json.loads(cf.read_text(encoding="utf-8")), 200, {}
        except Exception:
            pass

    client = await get_client()
    delay = 1.0
    status = 0
    hdrs: dict = {}
    for attempt in range(retries):
        try:
            async with _sem, client.stream("GET", url, params=params, headers=headers) as resp:
                status = resp.status_code
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                body = await _read_capped(resp, _MAX_JSON_BYTES) if status < 400 else b""
            if status == 429 or status >= 500:
                if attempt == retries - 1:
                    return None, status, hdrs
                await asyncio.sleep(delay)
                delay *= 2
                continue
            if status >= 400:
                # Hard client error (403 exhausted / 404 / 422) — don't retry.
                return None, status, hdrs
            if body is None:
                return None, status, hdrs
            data = json.loads(body)
            try:
                cf.write_text(json.dumps(data), encoding="utf-8")
            except Exception:
                pass
            return data, status, hdrs
        except Exception:
            if attempt == retries - 1:
                return None, status, hdrs
            await asyncio.sleep(delay)
            delay *= 2
    return None, status, hdrs


async def fetch_text(
    url: str,
    *,
    headers: Optional[dict] = None,
    retries: int = 2,
    timeout: float = 25.0,
    max_bytes: int = _MAX_TEXT_BYTES,
) -> Optional[str]:
    """GET raw text/HTML. Returns None on failure (used by the verifier + full-text extraction).

    Only public addresses are fetched. A body over ``max_bytes`` is cut there.
    """
    if not is_safe_url(url):
        return None
    client = await get_public_client()
    delay = 1.0
    for attempt in range(retries):
        try:
            async with _sem, client.stream("GET", url, headers=headers, timeout=timeout) as resp:
                resp.raise_for_status()
                body = await _read_capped(resp, max_bytes, truncate=True)
                encoding = resp.encoding or "utf-8"
            return None if body is None else body.decode(encoding, errors="replace")
        except BlockedURLError:
            return None
        except Exception:
            if attempt == retries - 1:
                return None
            await asyncio.sleep(delay)
            delay *= 2
    return None


async def fetch_bytes(
    url: str,
    *,
    headers: Optional[dict] = None,
    retries: int = 2,
    max_bytes: int = 8_000_000,
    total_timeout: float = _TOTAL_TIMEOUT,
) -> Optional[bytes]:
    """GET raw binary content (e.g. a PDF), capped at ``max_bytes``.

    Only public addresses are fetched. Returns None on any failure (network,
    status, oversize, or more than ``total_timeout`` seconds). Never raises.
    """
    if not is_safe_url(url):
        return None
    client = await get_public_client()
    delay = 1.0
    for attempt in range(retries):
        try:
            async with _sem, client.stream("GET", url, headers=headers) as resp:
                resp.raise_for_status()
                return await _read_capped(resp, max_bytes, total_timeout=total_timeout)
        except BlockedURLError:
            return None
        except Exception:
            if attempt == retries - 1:
                return None
            await asyncio.sleep(delay)
            delay *= 2
    return None


async def _probe_link(url: str) -> tuple[LinkState, int]:
    if not is_safe_url(url):
        return ("dead", 0)
    client = await get_public_client()
    status = 0
    # GET confirms whatever HEAD did not: many servers reject or mishandle HEAD.
    for method, timeout in (("HEAD", 12.0), ("GET", 15.0)):
        try:
            async with _sem, client.stream(method, url, timeout=timeout) as resp:
                status = resp.status_code
        except NameResolutionError as exc:
            return ("dead" if exc.permanent else "unknown", 0)
        except (BlockedURLError, httpx.TimeoutException):
            return ("unknown", 0)
        except Exception:
            status = 0
            continue
        if status < 400:
            return ("alive", status)
    return ("dead" if status in (404, 410) else "unknown", status)


async def check_link(url: str) -> LinkState:
    """Is a cited link alive? Never raises.

    "dead" needs evidence: 404/410, a name that does not exist, or a URL no
    reader could open (not http(s), or an internal host). Login walls, bot
    blocks, rate limits, server errors and timeouts say nothing about whether
    the page exists, so they are "unknown".
    """
    return (await _probe_link(url))[0]


async def check_url_alive(url: str) -> tuple[bool, int]:
    """Return (not known to be dead, status_code or 0). Used by the Verifier.

    Prefer :func:`check_link`, which keeps "unknown" apart from "alive".
    """
    state, status = await _probe_link(url)
    return (state != "dead", status)
