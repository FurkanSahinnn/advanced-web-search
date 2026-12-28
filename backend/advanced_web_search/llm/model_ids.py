"""
Model ids for agent CLIs installed on the user's machine.

Format: ``cli/<claude|codex|opencode>/<model>[#<effort>]``. ``<model>`` may itself
contain slashes (OpenCode uses ``provider/model``) and is ``default`` when the
CLI should decide. Everything else in the app treats these ids as opaque strings
and goes through this module to build or read them.
"""

from __future__ import annotations

from dataclasses import dataclass

CLI_PREFIX = "cli/"
CLI_PROVIDERS: tuple[str, ...] = ("claude", "codex", "opencode")
CLI_LABELS: dict[str, str] = {
    "claude": "Claude Code",
    "codex": "Codex",
    "opencode": "OpenCode",
}
DEFAULT_CLI_MODEL = "default"


@dataclass(frozen=True)
class CliModel:
    cli: str
    model: str = DEFAULT_CLI_MODEL
    effort: str | None = None


def is_cli(model_id: str | None) -> bool:
    """Whether an id is addressed to a CLI, even if it is malformed.

    A malformed ``cli/...`` id must still never reach litellm, so this checks the
    prefix only; ``parse_cli`` tells whether it can actually be used.
    """
    return isinstance(model_id, str) and model_id.startswith(CLI_PREFIX)


def parse_cli(model_id: str | None) -> CliModel | None:
    """Split a CLI model id into its parts; None when it is not a valid one."""
    if not is_cli(model_id):
        return None
    cli, _, rest = model_id[len(CLI_PREFIX):].strip().partition("/")
    model, _, effort = rest.partition("#")
    model, effort = model.strip(), effort.strip()
    if cli not in CLI_PROVIDERS or not model:
        return None
    return CliModel(cli=cli, model=model, effort=effort or None)


def format_cli(cli: str, model: str | None = None, effort: str | None = None) -> str:
    """Build a CLI model id; inverse of :func:`parse_cli`."""
    if cli not in CLI_PROVIDERS:
        raise ValueError(f"unknown CLI: {cli!r}")
    name = (model or "").strip() or DEFAULT_CLI_MODEL
    if "#" in name or name.startswith(CLI_PREFIX):
        raise ValueError(f"invalid CLI model name: {name!r}")
    level = (effort or "").strip()
    return f"{CLI_PREFIX}{cli}/{name}" + (f"#{level}" if level else "")
