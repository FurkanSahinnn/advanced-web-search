"""Where the running app can be reached, for programs that talk to it (the MCP server).

``serve`` writes its address into the data directory and, as another program may be
started from a folder that leads to another data directory, into the per-user one.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from . import __version__, paths
from .config import get_settings

FILENAME = "server.json"

log = logging.getLogger("advanced_web_search.runtime")


def _files() -> list[Path]:
    folders = [get_settings().data_path, paths.user_dir()]
    return [folder / FILENAME for folder in dict.fromkeys(folders)]


def write(url: str) -> None:
    content = json.dumps({"url": url, "pid": os.getpid(), "version": __version__})
    for file in _files():
        try:
            file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            partial = file.with_name(f"{FILENAME}.{os.getpid()}")
            partial.write_text(content, encoding="utf-8")
            os.replace(partial, file)
        except OSError as exc:
            log.debug("cannot write %s: %s", file, exc)


def remove() -> None:
    """Remove the files again, except those another server has replaced meanwhile."""
    for file in _files():
        if _read(file).get("pid") == os.getpid():
            try:
                file.unlink(missing_ok=True)
            except OSError as exc:
                log.debug("cannot remove %s: %s", file, exc)


def _read(file: Path) -> dict:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def urls() -> list[str]:
    """Addresses written by servers. One that crashed leaves its file behind, so ask first."""
    found = [_read(file).get("url") for file in _files()]
    return list(dict.fromkeys(u for u in found if isinstance(u, str) and u.startswith("http://")))
