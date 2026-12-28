"""Helpers around the stand-in programs in this folder."""

import json
import sys
from pathlib import Path

from advanced_web_search.llm.agent_cli import discovery

SCRIPT = Path(__file__).parent / "agent_cli.py"


class FakeCli:
    """Puts a stand-in program in place of a CLI and reads what it wrote down."""

    def __init__(self, monkeypatch, tmp_path):
        self._monkeypatch, self._tmp = monkeypatch, tmp_path
        self.log = tmp_path

    def install(self, name, scenario="ok", *, config_dir=None):
        cli = name.rstrip("12")
        self.log = self._tmp / f"{name}-{scenario}"
        self.log.mkdir(exist_ok=True)
        argv = (sys.executable, str(SCRIPT), name, scenario, str(self.log))
        installed = discovery.Installed(cli, SCRIPT, "known", argv, config_dir)
        self._monkeypatch.setattr(
            discovery, "find", lambda wanted: installed if wanted == cli else None
        )
        return f"cli/{cli}/default"

    def read(self, name):
        path = self.log / name
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text("utf-8").splitlines()]
