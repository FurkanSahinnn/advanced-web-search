"""Parsing and formatting of agent-CLI model ids."""

from __future__ import annotations

import pytest

from advanced_web_search.llm.model_ids import CliModel, format_cli, is_cli, parse_cli


@pytest.mark.parametrize("model_id, parts", [
    ("cli/claude/default", CliModel("claude", "default", None)),
    ("cli/claude/sonnet#high", CliModel("claude", "sonnet", "high")),
    ("cli/codex/gpt-x#", CliModel("codex", "gpt-x", None)),
    ("cli/opencode/anthropic/x#high", CliModel("opencode", "anthropic/x", "high")),
    ("cli/opencode/a/b/c", CliModel("opencode", "a/b/c", None)),
])
def test_parse(model_id, parts):
    assert parse_cli(model_id) == parts


@pytest.mark.parametrize("model_id", [
    "cli/claude", "cli/claude/", "cli/claude/#high", "cli/other/x", "cli/", "openai/gpt-x", "", None,
])
def test_parse_rejects(model_id):
    assert parse_cli(model_id) is None


def test_a_malformed_cli_id_is_still_a_cli_id():
    # so that it can never be handed to litellm
    assert is_cli("cli/other/x") and is_cli("cli/claude")
    assert not is_cli("anthropic/claude-x") and not is_cli(None)


def test_format_round_trips():
    for cli, model, effort in [
        ("claude", "sonnet", "high"), ("opencode", "anthropic/x", None), ("codex", "default", None),
    ]:
        assert parse_cli(format_cli(cli, model, effort)) == CliModel(cli, model, effort)
    assert format_cli("claude") == format_cli("claude", " ", "") == "cli/claude/default"


@pytest.mark.parametrize("args", [("nope",), ("claude", "a#b"), ("claude", "cli/claude/x")])
def test_format_rejects(args):
    with pytest.raises(ValueError):
        format_cli(*args)
