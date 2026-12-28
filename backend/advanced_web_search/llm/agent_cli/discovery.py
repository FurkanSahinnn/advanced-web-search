"""Find the user's ``claude`` / ``codex`` / ``opencode`` and decide how to start them.

Order: the path set in Settings, the usual install folders, PATH. The folders come
before PATH because a program started from a desktop icon does not see the PATH of
the user's shell.
"""

from __future__ import annotations

import logging
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

from ..errors import LLMError
from ..model_ids import CLI_LABELS, CLI_PROVIDERS
from . import process

log = logging.getLogger("advanced_web_search.agent_cli")

CONFIG_KEY = "cli_config"  # app_settings: {cli: {"path": ..., "config_dir": ...}}

PathSource = Literal["custom", "known", "path"]

# A custom path must have one of these names. Some npm packages name the native
# binary `<cli>.exe` on every system.
_BASENAMES = {
    "claude": {"claude", "claude.exe", "cli.js", "cli-wrapper.cjs"},
    "codex": {"codex", "codex.exe", "codex.js"},
    "opencode": {"opencode", "opencode.exe", "opencode-cli", "opencode-cli.exe"},
}
_SCRIPT_SUFFIXES = {".js", ".cjs", ".mjs"}
_SHELL_SUFFIXES = {".cmd", ".bat", ".ps1"}


@dataclass(frozen=True)
class Installed:
    """A CLI that can be started: ``argv`` is the launcher without arguments."""
    cli: str
    path: Path
    source: PathSource
    argv: tuple[str, ...]
    config_dir: Optional[str] = None


# --------------------------------------------------------------------------- #
# Saved overrides
# --------------------------------------------------------------------------- #

def saved_config(cli: str) -> dict[str, str | None]:
    from ...db import repositories

    try:
        data = repositories.get_setting(CONFIG_KEY)
    except Exception:
        data = None
    entry = data.get(cli) if isinstance(data, dict) else None
    entry = entry if isinstance(entry, dict) else {}
    return {
        key: value if isinstance(value := entry.get(key), str) and value else None
        for key in ("path", "config_dir")
    }


def save_config(cli: str, **changes: str | None) -> None:
    from ...db import repositories

    data = repositories.get_setting(CONFIG_KEY)
    data = dict(data) if isinstance(data, dict) else {}
    entry = {**saved_config(cli), **changes}
    data[cli] = {k: v for k, v in entry.items() if v}
    data = {k: v for k, v in data.items() if v}
    if data:
        repositories.set_setting(CONFIG_KEY, data)
    else:
        repositories.delete_setting(CONFIG_KEY)


# --------------------------------------------------------------------------- #
# Checking what the user typed
# --------------------------------------------------------------------------- #

def _refuse(cli: str, message: str) -> LLMError:
    return LLMError("bad_request", message, provider=cli)


def _absolute(cli: str, raw: str) -> Path:
    raw = raw.strip().strip('"')
    if "\0" in raw or "\n" in raw:
        raise _refuse(cli, "The path contains invalid characters.")
    if raw.replace("/", "\\").startswith("\\\\"):
        # Merely looking at a network path sends the user's Windows credentials there.
        raise _refuse(cli, "Network paths are not allowed.")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise _refuse(cli, "Enter the full path, starting at the root folder.")
    return path


def check_path(cli: str, raw: str) -> Path:
    """Validate a custom executable path. Raises LLMError(bad_request).

    Whoever can set this decides which program we run, hence the short list of
    names; the caller also has the program identify itself.
    """
    path = _absolute(cli, raw)
    if path.name.lower() not in _BASENAMES[cli]:
        names = ", ".join(sorted(_BASENAMES[cli]))
        raise _refuse(
            cli, f"This is not a {CLI_LABELS[cli]} program: the file must be named {names}."
        )
    problem = _unusable(path)
    # A place we would look at by ourselves is no riskier when it is typed in.
    if not problem and path not in (known for known, _ in candidates(cli)):
        problem = _foreign(path)
    if problem:
        raise _refuse(cli, f"{path}: {problem}")
    return path


def check_config_dir(cli: str, raw: str) -> Path:
    path = _absolute(cli, raw)
    if not path.is_dir():
        raise _refuse(cli, f"{path} is not an existing folder.")
    # The settings in it can name programs to run.
    if problem := _foreign(path, folder=True):
        raise _refuse(cli, f"{path}: {problem}")
    return path


def _foreign(path: Path, *, folder: bool = False) -> str | None:
    """Why another user of this computer decides what is at ``path``, or None.

    The API has no login, so every local user can reach it. Without this check they
    could have us run a program of theirs, with the rights of our user.
    """
    if os.name == "nt":
        return None
    trusted = {0, os.geteuid()}
    real = path.resolve()
    if any(p.lstat().st_uid not in trusted for p in {path, *path.parents, real, *real.parents}):
        return "belongs to another user of this computer."
    info = real.stat()
    if folder and info.st_mode & stat.S_IWOTH and (
        info.st_mode & stat.S_ISVTX or info.st_uid != os.geteuid()
    ):
        return "every user of this computer can write to it."
    return None


def _unusable(path: Path) -> str | None:
    try:
        if not stat.S_ISREG(path.stat().st_mode):  # follows symlinks
            return "not a file."
    except OSError:
        return "no such file."
    if os.name != "nt" and path.suffix not in _SCRIPT_SUFFIXES and not os.access(path, os.X_OK):
        return "not executable."
    return None


# --------------------------------------------------------------------------- #
# Looking for it
# --------------------------------------------------------------------------- #

def _version_dirs(parent: Path) -> list[Path]:
    """Subfolders named after a version, newest first (2.10 before 2.9)."""
    found = []
    try:
        for entry in parent.iterdir():
            if match := re.match(r"v?(\d+(?:\.\d+)*)", entry.name):
                found.append(([int(n) for n in match[1].split(".")], entry))
    except OSError:
        return []
    return [entry for _, entry in sorted(found, key=lambda f: (f[0], f[1].name), reverse=True)]


def _known_posix(cli: str, home: Path) -> list[Path]:
    folders = [
        home / ".local/bin",
        *([home / ".opencode/bin"] if cli == "opencode" else []),
        *([home / ".claude/local"] if cli == "claude" else []),
        home / ".bun/bin",
        home / ".volta/bin",
        home / ".npm-global/bin",
        home / ".local/share/pnpm",
        home / "Library/pnpm",
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
        Path("/home/linuxbrew/.linuxbrew/bin"),
        *(d / "bin" for d in _version_dirs(home / ".nvm/versions/node")),
        home / ".local/share/fnm/aliases/default/bin",
        home / ".local/share/mise/shims",
        home / ".asdf/shims",
    ]
    return [folder / cli for folder in folders]


def _npm_windows(cli: str, modules: Path) -> list[Path]:
    """The real entry points behind npm's .cmd/.ps1 shims, native binaries first."""
    if cli == "claude":
        package = modules / "@anthropic-ai/claude-code"
        return [package / "bin/claude.exe", package / "cli.js", package / "cli-wrapper.cjs"]
    if cli == "codex":
        package = modules / "@openai/codex"
        natives = [
            base / f"codex-win32-{arch}/vendor/{triple}-pc-windows-msvc/bin/codex.exe"
            for arch, triple in (("x64", "x86_64"), ("arm64", "aarch64"))
            for base in (package / "node_modules/@openai", modules / "@openai")
        ]
        return [*natives, package / "bin/codex.js"]
    return [modules / "@opencode/cli/bin/opencode.exe", modules / "opencode-ai/bin/opencode.exe"]


def _known_windows(cli: str, home: Path) -> list[Path]:
    exe = f"{cli}.exe"
    local = Path(os.getenv("LOCALAPPDATA") or home / "AppData/Local")
    roaming = Path(os.getenv("APPDATA") or home / "AppData/Roaming")
    paths = [
        home / ".local/bin" / exe,
        *([home / ".opencode/bin" / exe] if cli == "opencode" else []),
        local / "Programs" / cli / exe,
        local / "Microsoft/WinGet/Links" / exe,
        home / ".bun/bin" / exe,
        local / "Volta/bin" / exe,
        home / "scoop/shims" / exe,
        *_npm_windows(cli, roaming / "npm/node_modules"),
        *_npm_windows(cli, local / "pnpm/global/5/node_modules"),
    ]
    if cli == "opencode":  # the desktop app keeps one CLI per release
        paths += [
            d / "opencode-cli.exe" for d in _version_dirs(roaming / "ai.opencode.desktop/cli")
        ]
    return paths


def _on_path(cli: str) -> list[Path]:
    out: list[Path] = []
    for entry in (os.getenv("PATH") or "").split(os.pathsep):
        folder = Path(entry)
        if not entry or not folder.is_absolute():
            continue  # "." must not make us run a file from the current folder
        if os.name == "nt":
            out += [folder / f"{cli}.exe", *_npm_windows(cli, folder / "node_modules")]
        else:
            out.append(folder / cli)
    return out


def candidates(cli: str) -> list[tuple[Path, PathSource]]:
    """Every place that is looked at, in order, without duplicates."""
    home = Path.home()
    known = _known_windows(cli, home) if os.name == "nt" else _known_posix(cli, home)
    out: dict[Path, PathSource] = {}
    for path in known:
        out.setdefault(path, "known")
    for path in _on_path(cli):
        out.setdefault(path, "path")
    return list(out.items())


def _node(beside: Path) -> str | None:
    """Node.js from PATH, else from the folder of the script.

    Not shutil.which: it accepts relative PATH entries and, on Windows, looks into the
    current folder first, where a downloaded project may have a node.exe.
    """
    name = "node.exe" if os.name == "nt" else "node"
    folders = [Path(entry) for entry in (os.getenv("PATH") or "").split(os.pathsep) if entry]
    return next(
        (str(f / name) for f in (*folders, beside) if f.is_absolute() and _unusable(f / name) is None),
        None,
    )


def _launcher(cli: str, path: Path) -> tuple[str, ...]:
    """argv for ``path``. Raises LLMError when it must not or cannot be started."""
    suffix = path.suffix.lower()
    if suffix in _SHELL_SUFFIXES:
        # cmd.exe re-parses the arguments, which cannot be quoted reliably.
        raise _refuse(cli, f"{path} is a shell wrapper. Choose the program itself.")
    if suffix not in _SCRIPT_SUFFIXES:
        return (str(path),)
    node = _node(path.parent)
    if node is None:
        raise LLMError(
            "unavailable", f"{CLI_LABELS[cli]} needs Node.js, which was not found.", provider=cli
        )
    return (node, str(path))


def custom(cli: str, raw: str, config_dir: str | None = None) -> Installed:
    path = check_path(cli, raw)
    return Installed(cli, path, "custom", _launcher(cli, path), config_dir)


def find(cli: str) -> Installed | None:
    """The CLI to use, or None. Raises LLMError when the custom path is unusable.

    Touches the file system only; nothing is started.
    """
    if cli not in CLI_PROVIDERS:
        raise ValueError(f"unknown CLI: {cli!r}")
    saved = saved_config(cli)
    config_dir = saved["config_dir"]
    if saved["path"]:
        # Checked again: the file may have been replaced since it was saved.
        return custom(cli, saved["path"], config_dir)
    problem: LLMError | None = None
    for path, source in candidates(cli):
        if _unusable(path) is None:
            try:
                return Installed(cli, path, source, _launcher(cli, path), config_dir)
            except LLMError as exc:  # a script without Node.js; there may be a binary
                problem = problem or exc
    if problem:
        raise problem
    return None


# --------------------------------------------------------------------------- #
# Version
# --------------------------------------------------------------------------- #

_VERSION_RE = re.compile(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?")
_versions: dict[tuple, str] = {}


def _identify(cli: str, output: str) -> str | None:
    """The version in ``--version`` output, or None if another program answered."""
    line = next((ln.strip() for ln in output.splitlines() if _VERSION_RE.search(ln)), "")
    match = _VERSION_RE.search(line)
    if match is None:
        return None
    rest = (line[: match.start()] + line[match.end():]).lower()
    expected = {
        "claude": "claude" in rest,
        "codex": "codex" in rest,
        # 1.x prints the bare number, 2.x "opencode v2.6.7".
        "opencode": "opencode" in rest or not rest.strip(" v"),
    }
    return match[0] if expected[cli] else None


async def version(installed: Installed) -> str:
    """Ask the program for its version; remembered until the file changes.

    Raises LLMError when it does not identify itself as the expected CLI.
    """
    try:
        info = installed.path.stat()
    except OSError as exc:
        raise not_found(installed.cli) from exc
    key = (installed.argv, info.st_mtime_ns, info.st_size, info.st_ino)
    if key not in _versions:
        code, output = await process.run(installed.cli, [*installed.argv, "--version"])
        found = _identify(installed.cli, output) if code == 0 else None
        if found is None:
            raise LLMError(
                "unavailable",
                f"{installed.path} did not identify itself as {CLI_LABELS[installed.cli]}.",
                provider=installed.cli,
            )
        _versions[key] = found
    return _versions[key]


def version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", value.split("-")[0])[:3])


def in_container() -> bool:
    return os.getenv("AWSEARCH_CONTAINER") == "1"


def not_found(cli: str) -> LLMError:
    if in_container():
        return LLMError(
            "not_installed",
            f"{CLI_LABELS[cli]} is not reachable: this app runs in a container and cannot use "
            "programs installed on the host. Run the app directly on your computer to use it.",
            provider=cli,
        )
    return LLMError(
        "not_installed",
        f"{CLI_LABELS[cli]} was not found on this computer. Install it, or set its path in "
        "Settings.",
        provider=cli,
    )
