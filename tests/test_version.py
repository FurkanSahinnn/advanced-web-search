"""pyproject.toml is the only source of the version."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import advanced_web_search

ROOT = Path(__file__).resolve().parent.parent


def test_every_version_matches_pyproject():
    expected = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"]["version"]
    package_json = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert advanced_web_search.__version__ == expected
    assert package_json["version"] == expected
