"""Where the app keeps its data, and which `.env` files it reads.

Data directory, first match wins:
    1. AWSEARCH_DATA_DIR (environment or a `.env` file)
    2. <source checkout>/data, when it already holds the app's database
    3. a per-user directory (platformdirs)

2 keeps installs from before the per-user directory working in place. A database
in ./data of any other folder is only pointed out, never opened: its settings
choose which programs run, and the folder may be somebody else's download.
Nothing here moves, copies or deletes data.
"""

from __future__ import annotations

import os
import re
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

# Names worth a note when the `.env` that sets them is not read.
_APP_VARIABLE = re.compile(r"AWSEARCH_\w+|\w+_API_KEY|HF_TOKEN|GITHUB_TOKEN|GH_TOKEN")


def source_checkout() -> Path | None:
    """The repository root when running from a checkout, None when installed."""
    root = _PACKAGE_DIR.parents[1]
    if _PACKAGE_DIR.parent.name == "backend" and (root / "pyproject.toml").is_file():
        return root
    return None


def user_dir() -> Path:
    return Path(user_data_dir(APP_DIR_NAME, appauthor=False))


def default_data_dir() -> Path:
    """The data directory to use when AWSEARCH_DATA_DIR is not set."""
    root = source_checkout()
    if root is not None and (root / "data" / DB_FILENAME).is_file():
        return root / "data"
    return user_dir()


def unused_local_data() -> Path | None:
    """./data when it holds a database that is not used, for the start-up banner."""
    local = Path.cwd() / "data"
    if os.getenv("AWSEARCH_DATA_DIR") or not (local / DB_FILENAME).is_file():
        return None
    return None if local.resolve() == default_data_dir().resolve() else local


def describe_data_dir(path: Path) -> str:
    """Short reason why `path` is the data directory, for the start-up banner."""
    if os.getenv("AWSEARCH_DATA_DIR"):
        return "from AWSEARCH_DATA_DIR"
    if path == user_dir().resolve():
        return "per-user default"
    return "existing database found here"


def _load(path: Path, *, ours: bool = True) -> None:
    from dotenv import dotenv_values, load_dotenv

    try:
        path = path.expanduser().resolve()
        if path in loaded_env_files or not path.is_file():
            return
        # utf-8-sig also accepts the BOM that Windows editors add.
        if ours:
            load_dotenv(path, override=False, encoding="utf-8-sig")
            loaded_env_files.append(path)
        elif any(map(_APP_VARIABLE.fullmatch, dotenv_values(path, encoding="utf-8-sig"))):
            print(f"NOTE: {path} is not read, because this folder is not the app's own. "
                  f"If the settings are yours, put them in {user_dir() / '.env'}.",
                  file=sys.stderr)
    except (OSError, UnicodeError) as exc:
        print(f"WARNING: could not read {path}: {exc}", file=sys.stderr)


def load_env_files() -> None:
    """Load `.env` files into the process environment.

    os.environ is the target (not only pydantic Settings) because provider-key
    detection and litellm read keys such as ANTHROPIC_API_KEY from there. A
    variable that is already set always wins, so the order below is also the
    precedence: environment, <checkout>/.env, <user dir>/.env, <data dir>/.env.

    A `.env` in any other start folder is not read. It can belong to a downloaded
    project, and could redirect requests that carry the user's keys
    (OPENAI_API_BASE), load code (LD_PRELOAD) or name a prepared data folder.
    """
    if os.getenv("AWSEARCH_SKIP_DOTENV"):
        return
    ours = [d for d in (source_checkout(), user_dir()) if d is not None]
    for directory in ours:
        _load(directory / ".env")
    # Last, because the files above may set AWSEARCH_DATA_DIR.
    ours.append(Path(os.getenv("AWSEARCH_DATA_DIR") or default_data_dir()))
    _load(ours[-1] / ".env")
    cwd = Path.cwd().resolve()
    if cwd not in [d.expanduser().resolve() for d in ours]:
        _load(cwd / ".env", ours=False)
