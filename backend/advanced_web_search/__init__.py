"""Advanced Web Search — local-first multi-agent deep research workbench."""

from __future__ import annotations

from pathlib import Path


def _read_version() -> str:
    """The version from pyproject.toml, its only source.

    A checkout reads the file itself because the metadata of an editable install
    goes stale; an installed wheel reads its metadata.
    """
    package = Path(__file__).resolve().parent
    pyproject = package.parents[1] / "pyproject.toml"
    if package.parent.name == "backend" and pyproject.is_file():
        import tomllib

        try:
            return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
        except (OSError, ValueError, KeyError):
            pass

    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("advanced-web-search")
    except PackageNotFoundError:
        return "0.0.0+unknown"


__version__ = _read_version()
