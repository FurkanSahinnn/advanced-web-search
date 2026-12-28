"""How to add the MCP server to the agent CLIs: the commands shown in the settings."""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import Optional

from .llm.agent_cli import status
from .llm.agent_cli.discovery import in_container
from .llm.model_ids import CLI_LABELS

NAME = "advanced-web-search"
_REPOSITORY = "git+https://github.com/FurkanSahinnn/advanced-web-search"


def server_command() -> list[str]:
    """The command line that starts the MCP server of this very installation."""
    if _is_temporary(Path(sys.prefix)):
        # `uvx` runs the app from a cache folder that may be gone tomorrow.
        return [shutil.which("uvx") or "uvx", "--from", _REPOSITORY, NAME, "mcp"]
    script = NAME + (".exe" if os.name == "nt" else "")
    # Next to Python in a virtual environment, in "Scripts" of a Windows installation.
    for folder in (Path(sys.executable).parent, Path(sysconfig.get_path("scripts"))):
        if (folder / script).is_file():
            return [str(folder / script), "mcp"]
    # -P: Python must not import modules from the project the agent works on.
    return [sys.executable, "-P", "-m", "advanced_web_search", "mcp"]


def _is_temporary(prefix: Path) -> bool:
    return any(part.startswith(("archive-v", "environments-v", "builds-v")) for part in prefix.parts)


def quote(args: list[str]) -> str:
    """One line for the user's shell; on Windows it works in PowerShell and cmd."""
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


def _codex_toml(command: list[str]) -> str:
    # A JSON string is a valid TOML basic string, except that TOML wants DEL escaped.
    program, *args = command
    return (f"[mcp_servers.{NAME}]\n"
            f"command = {json.dumps(program, ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}\n")


def _config_dir(env: str, default: str) -> str:
    return os.getenv(env) or default


def info(opencode_major: Optional[int] = None) -> dict:
    """``GET /api/settings/mcp`` without the list of tools."""
    reason = None
    if in_container():
        reason = ("The app runs in a container, and programs on your computer cannot start a command "
                  "inside it. Install the app on the computer itself to use it from there.")
    elif importlib.util.find_spec("mcp") is None:
        reason = "The Python package 'mcp' is missing. Run the app's setup again."
    if reason:
        return {"available": False, "reason": reason, "clients": [
            {"id": cli, "label": label, "command": None, "config_snippet": None, "config_path_hint": None}
            for cli, label in CLI_LABELS.items()]}

    command = server_command()
    program, *args = command
    # 2.x keeps the servers one level deeper and adds to the project unless told otherwise.
    v2 = opencode_major is not None and opencode_major >= 2
    entry = {NAME: {"type": "local", "command": command}}
    opencode = {"mcp": {"servers": entry} if v2 else entry}
    details = {
        "claude": (
            ["claude", "mcp", "add", "--scope", "user", NAME, "--", *command],
            json.dumps({"mcpServers": {NAME: {"type": "stdio", "command": program, "args": args}}},
                       indent=2, ensure_ascii=False),
            os.path.join(_config_dir("CLAUDE_CONFIG_DIR", "~"), ".claude.json"),
        ),
        "codex": (
            ["codex", "mcp", "add", NAME, "--", *command],
            _codex_toml(command),
            os.path.join(_config_dir("CODEX_HOME", "~/.codex"), "config.toml"),
        ),
        "opencode": (
            ["opencode", "mcp", "add", *(["--global"] if v2 else []), NAME, "--", *command],
            json.dumps(opencode, indent=2, ensure_ascii=False),
            os.path.join(_config_dir("XDG_CONFIG_HOME", "~/.config"), "opencode", "opencode.json"),
        ),
    }
    return {"available": True, "reason": None, "clients": [
        {"id": cli, "label": label, "command": quote(details[cli][0]),
         "config_snippet": details[cli][1], "config_path_hint": details[cli][2]}
        for cli, label in CLI_LABELS.items()]}


async def opencode_major() -> Optional[int]:
    """The major version of the installed OpenCode, if that is quickly found out."""
    if in_container():
        return None
    try:
        version = str((await status.get("opencode", wait=3.0)).get("version") or "")
        return int(version.split(".")[0])
    except (ValueError, TypeError):
        return None
