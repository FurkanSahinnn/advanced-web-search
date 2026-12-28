"""Where the app keeps its data, and which `.env` files it reads.

Data directory, first match wins:
    1. AWSEARCH_DATA_DIR (environment or a `.env` file)
    2. ./data, when it already holds the app's database
    3. <source checkout>/data, when it already holds the app's database
    4. a per-user directory (platformdirs)

2 and 3 keep installs from before the per-user directory working in place.
Nothing here moves, copies or deletes data.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from platformdirs import user_data_dir

APP_DIR_NAME = "advanced-web-search"
# The legacy file name survives the project rename so that existing local
# databases keep working without a migration. It is never shown in the UI.
DB_FILENAME = "lumina.db"

_PACKAGE_DIR = Path(__file__).resolve().parent

# `.env` files read by `load_env_files`, for the start-up banner.
loaded_env_files: list[Path] = []


def source_checkout() -> Path | None:
    """The repository root when running from a checkout, None when installed."""
    root = _PACKAGE_DIR.parents[1]
    if _PACKAGE_DIR.parent.name == "backend" and (root / "pyproject.toml").is_file():
        return root
    return None


def user_dir() -> Path:
    return Path(user_data_dir(APP_DIR_NAME, appauthor=False))


def _legacy_dirs() -> list[Path]:
    roots = [Path.cwd(), source_checkout()]
    return [root / "data" for root in roots if root is not None]


def default_data_dir() -> Path:
    """The data directory to use when AWSEARCH_DATA_DIR is not set."""
    for candidate in _legacy_dirs():
        if (candidate / DB_FILENAME).is_file():
            return candidate
    return user_dir()


def describe_data_dir(path: Path) -> str:
    """Short reason why `path` is the data directory, for the start-up banner."""
    if os.getenv("AWSEARCH_DATA_DIR"):
        return "from AWSEARCH_DATA_DIR"
    if path == user_dir().resolve():
        return "per-user default"
    return "existing database found here"


def _load(path: Path) -> None:
    from dotenv import load_dotenv

    try:
        path = path.expanduser().resolve()
        if path in loaded_env_files or not path.is_file():
            return
        # utf-8-sig also accepts the BOM that Windows editors add.
        load_dotenv(path, override=False, encoding="utf-8-sig")
        loaded_env_files.append(path)
    except (OSError, UnicodeError) as exc:
        print(f"WARNING: could not read {path}: {exc}", file=sys.stderr)


def load_env_files() -> None:
    """Load `.env` files into the process environment.

    os.environ is the target (not only pydantic Settings) because provider-key
    detection and litellm read keys such as ANTHROPIC_API_KEY from there. A
    variable that is already set always wins, so the order below is also the
    precedence: environment, ./.env, <checkout>/.env, <user dir>/.env,
    <data dir>/.env.
    """
    if os.getenv("AWSEARCH_SKIP_DOTENV"):
        return
    root = source_checkout()
    for directory in (Path.cwd(), root, user_dir()):
        if directory is not None:
            _load(directory / ".env")
    # Last, because the files above may set AWSEARCH_DATA_DIR.
    _load(Path(os.getenv("AWSEARCH_DATA_DIR") or default_data_dir()) / ".env")
