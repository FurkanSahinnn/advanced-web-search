"""
Loading of the local ONNX models, shared by the embedder and the reranker.

fastembed retries a failing download for minutes and per model id, so on a
machine without access to the model hub every call would hang. Here the disk
cache is tried first, the hub is probed once before anything is downloaded, and
a failure is remembered for a while so callers degrade at once.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

import httpx

log = logging.getLogger("advanced_web_search.models")

RETRY_AFTER = 600.0  # seconds before a failed load is tried again
_PROBE_TIMEOUT = 5.0


def hub_reachable() -> bool:
    """Whether the model hub answers at all. Any HTTP status counts."""
    endpoint = os.environ.get("HF_ENDPOINT") or "https://huggingface.co"
    try:
        httpx.head(endpoint, timeout=_PROBE_TIMEOUT)
        return True
    except Exception as exc:
        log.warning("model hub %s is not reachable: %s", endpoint, exc)
        return False


def load_first(
    candidates: list[str], create: Callable[[str, bool], Any], *, download: bool = True
) -> Optional[tuple[Any, str]]:
    """The first model that loads, as (model, id); None when none does.

    ``create(model_id, local_files_only)`` builds the model. For each id the cached
    copy is preferred; a download is attempted only while the hub is reachable, and
    after one failed download only cached copies of the other ids are considered.
    With ``download`` off, that is so from the start.
    """
    can_download: Optional[bool] = None if download else False
    for model_id in candidates:
        try:
            return create(model_id, True), model_id
        except Exception as exc:
            log.debug("no usable cached copy of %s: %s", model_id, exc)
        if can_download is None:
            can_download = hub_reachable()
        if not can_download:
            continue
        try:
            return create(model_id, False), model_id
        except ValueError as exc:  # not a model fastembed knows: the next one may be
            log.warning("model %s could not be loaded: %s", model_id, exc)
        except Exception as exc:
            log.warning("download of model %s failed: %s", model_id, exc)
            can_download = False
    return None


class Cooldown:
    """Remembers a failed load for ``RETRY_AFTER`` seconds."""

    def __init__(self) -> None:
        self._failed_at: Optional[float] = None

    def start(self) -> None:
        self._failed_at = time.monotonic()

    def clear(self) -> None:
        self._failed_at = None

    @property
    def active(self) -> bool:
        return self._failed_at is not None and time.monotonic() - self._failed_at < RETRY_AFTER


def cache_size_mb(path: Path) -> int:
    """Size of the model cache, to show how far a download has come."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size  # not the snapshot symlinks
            except OSError:
                continue
    return total // 1_000_000
