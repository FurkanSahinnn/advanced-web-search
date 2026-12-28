"""The environment and the scratch folders the CLI processes get.

Keys are removed for two reasons: with an API key in its environment a CLI bills
that key instead of using the login, and text from unknown web pages is about to
be handled by that process.
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import stat
import tempfile
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

# Provider settings and credentials, our own settings, and what a surrounding
# Claude Code / Codex / OpenCode session leaves behind for its children.
_DROP_PREFIXES = (
    "ANTHROPIC_", "CLAUDE", "OPENAI_", "CODEX_", "OPENCODE", "AWS_", "GOOGLE_", "GEMINI_",
    "AZURE_", "GROQ_", "DEEPSEEK_", "OPENROUTER_", "MISTRAL_", "XAI_", "HF_", "HUGGING",
    "TAVILY_", "BRAVE_", "GITHUB_", "GH_", "AWSEARCH_",
)
_DROP_SECRETS = re.compile(
    r"(?:^|_)(?:API_?KEY|ACCESS_KEY(?:_ID)?|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)(?:_|$)"
)
# Would load code into the CLI (and the last two change which code runs).
_DROP_NAMES = frozenset({"NODE_OPTIONS", "BUN_OPTIONS", "BUN_INSPECT_PRELOAD", "AI_AGENT"})

# Kept although a rule above matches: login methods and connection settings.
_KEEP = {
    "claude": frozenset({
        "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH",
        "CLAUDE_CODE_CERT_STORE", "CLAUDE_CODE_CLIENT_CERT", "CLAUDE_CODE_CLIENT_KEY",
        "CLAUDE_CODE_PROXY_RESOLVES_HOSTS",
    }),
    "codex": frozenset({"CODEX_HOME", "CODEX_CA_CERTIFICATE"}),
    "opencode": frozenset(),
}


def child_env(
    cli: str, extra: Mapping[str, str] | None = None, *, source: Mapping[str, str] | None = None
) -> dict[str, str]:
    """A copy of our environment without keys and session leftovers, plus ``extra``."""
    keep = _KEEP[cli]
    env: dict[str, str] = {}
    for name, value in (os.environ if source is None else source).items():
        upper = name.upper()
        if upper not in keep and (
            upper.startswith(_DROP_PREFIXES) or upper in _DROP_NAMES or _DROP_SECRETS.search(upper)
        ):
            continue
        env[name] = value
    env.update(extra or {})
    return env


# --------------------------------------------------------------------------- #
# Scratch folders
# --------------------------------------------------------------------------- #

_root: Path | None = None
_lock = threading.Lock()


def _is_ours(folder: Path) -> bool:
    try:
        info = folder.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and (os.name == "nt" or info.st_uid == os.geteuid())


def scratch(name: str) -> Path:
    """A folder of our own, readable by this user only and removed at exit.

    It is outside the user's projects on purpose: the CLIs look for instructions
    and settings in their working directory and its parents.
    """
    global _root
    with _lock:
        # Also after a cleaner emptied /tmp; another user may have taken the name since.
        if _root is None or not _is_ours(_root):
            _root = Path(tempfile.mkdtemp(prefix="aws-cli-")).resolve()
        path = _root / name
        path.mkdir(mode=0o700, exist_ok=True)
        return path


def remove_scratch() -> None:
    global _root
    with _lock:
        root, _root = _root, None
    if root is not None:
        shutil.rmtree(root, ignore_errors=True)


atexit.register(remove_scratch)


@contextmanager
def prompt_file(text: str) -> Iterator[Path]:
    """The system prompt as a private temporary file.

    A file because argv is visible to other users and has a length limit.
    """
    fd, name = tempfile.mkstemp(prefix="system-", suffix=".txt", dir=scratch("prompts"))
    path = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace", newline="") as f:
            f.write(text)
        yield path
    finally:
        try:
            path.unlink()
        except OSError:
            pass  # Windows: still open in a process that is being killed
