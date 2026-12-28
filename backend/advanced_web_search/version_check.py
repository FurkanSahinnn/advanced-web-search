"""Is there a newer release? Asked only when the user presses the button."""

from __future__ import annotations

import re
from typing import Optional

import httpx

from . import __version__

_LATEST = "https://api.github.com/repos/FurkanSahinnn/advanced-web-search/releases/latest"
_TIMEOUT = 10.0


def _parse(version: str) -> Optional[tuple[tuple[int, ...], bool]]:
    """(numbers, is final) of "v1.2.3" or "1.3.0rc1"; comparable, None if unreadable."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)(.*)$", version, re.S)
    if not m:
        return None
    numbers = [int(n) for n in m[1].split(".")]
    while numbers and numbers[-1] == 0:
        numbers.pop()  # 1.2 == 1.2.0
    return tuple(numbers), not re.match(r"[-_.]?(a|b|c|rc|alpha|beta|pre|dev)", m[2], re.I)


def is_newer(latest: str, current: str) -> bool:
    new, old = _parse(latest), _parse(current)
    return bool(new and old and new > old)


async def check() -> dict:
    out = {"current": __version__, "latest": None, "update_available": False,
           "url": None, "error": None}
    try:
        # Not the shared client: its User-Agent carries the user's contact address.
        # GitHub refuses requests without one, so this names the program and nothing else.
        async with httpx.AsyncClient(
            timeout=_TIMEOUT, follow_redirects=True, headers={"User-Agent": "advanced-web-search"},
        ) as client:
            resp = await client.get(_LATEST, headers={"Accept": "application/vnd.github+json"})
        if resp.status_code == 404:
            return {**out, "error": "No release has been published yet."}
        if resp.status_code in (403, 429):
            return {**out, "error": "GitHub is refusing requests for the moment. Try again later."}
        resp.raise_for_status()
        release = resp.json()
        latest = str(release["tag_name"]).strip()
        url = str(release.get("html_url") or "")
    except httpx.HTTPStatusError as exc:
        return {**out, "error": f"GitHub answered with status {exc.response.status_code}."}
    except httpx.HTTPError:
        return {**out, "error": "GitHub could not be reached."}
    except (ValueError, KeyError, TypeError):
        return {**out, "error": "GitHub's answer could not be read."}
    return {
        **out,
        "latest": re.sub(r"^v(?=\d)", "", latest),
        "update_available": is_newer(latest, __version__),
        "url": url if url.startswith("https://github.com/") else None,
    }
