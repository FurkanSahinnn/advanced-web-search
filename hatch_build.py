"""Build hook: refuse to build a wheel that would install without its UI.

`pip install -e .` is not affected, because an editable install picks up the SPA
whenever it gets built.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

_MESSAGE = """\
The web UI is not built, so this wheel would install without it.
Build it first (needs Node.js 20+ and pnpm):

    pnpm --dir frontend install
    pnpm --dir frontend build

Set AWSEARCH_ALLOW_NO_UI=1 to build an API-only wheel anyway."""


class WebUIHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if version == "editable":
            return
        index = Path(self.root, "backend", "advanced_web_search", "web", "index.html")
        if index.is_file():
            return
        if os.environ.get("AWSEARCH_ALLOW_NO_UI") == "1":
            self.app.display_warning("Building an API-only wheel: the web UI is not built.")
            return
        raise RuntimeError(_MESSAGE)
