"""The agent CLIs as LLM providers, against the stand-in programs in fakes/agent_cli.py."""

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from advanced_web_search.llm import agent_cli, provider
from advanced_web_search.llm.agent_cli import base, env, process, status
from advanced_web_search.llm.errors import LLMError

# conftest replaces these with fakes for the graph tests; keep the originals.
_REAL = {name: getattr(provider, name) for name in ("chat", "chat_json", "chat_stream")}

MSGS = [{"role": "system", "content": "SYSTEM çöğ {env:HOME}"}, {"role": "user", "content": "Hi"}]
HELLO = "Hello dünya 🌍"
ALL = ["claude", "codex", "opencode1", "opencode2"]

posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX process semantics")


@pytest.fixture(autouse=True)
def real_provider(monkeypatch):
    for name, function in _REAL.items():
        monkeypatch.setattr(provider, name, function)


@pytest.fixture
def quick(monkeypatch):
    """Short time limits. The handshake keeps enough to start Python on a slow machine."""
    monkeypatch.setattr(
        agent_cli, "TIMEOUTS", base.Timeouts(handshake=20, idle=3.0, total=60, stall=0.4)
    )


async def fails(model, messages=MSGS):
    with pytest.raises(LLMError) as info:
        await provider.chat(model, messages)
    return info.value


async def gone(pids, seconds=5.0):
    """Whether all these processes end in time (a zombie has ended)."""
    def alive(pid):
        try:
            return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False

    deadline = time.monotonic() + seconds
    while any(alive(p) for p in pids):
        if time.monotonic() > deadline:
            return False
        await asyncio.sleep(0.02)
    return True


# --------------------------------------------------------------------------- #
# A normal turn
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", ALL)
async def test_a_turn_streams_text_and_records_the_usage(fake_cli, name):
    model = fake_cli.install(name)
    usage = provider.begin_cost_capture()
    try:
        parts = [t async for t in provider.chat_stream(model, MSGS)]
    finally:
        provider.reset_cost_capture()
    assert "".join(parts) == HELLO and len(parts) == 3
    # Cached input and thinking count too; a subscription costs nothing per call.
    assert (usage["prompt_tokens"], usage["completion_tokens"]) == (3210, 40)
    assert (usage["cost_usd"], usage["calls"]) == (0.0, 1)
    assert (usage["subscription_calls"], usage["subscription_tokens"]) == (1, 3250)
    assert usage["by_role"][model]["subscription"] is True
    assert fake_cli.read("system") == [MSGS[0]["content"]] or name == "codex"
    assert await gone(fake_cli.read("pids"))
    assert not process._live


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("scenario", ["malformed", "stderr_flood"])
async def test_noise_around_the_protocol_is_ignored(fake_cli, name, scenario):
    assert await provider.chat(fake_cli.install(name, scenario), MSGS) == HELLO


@pytest.mark.parametrize("name", ALL)
async def test_lines_longer_than_the_default_buffer(fake_cli, name):
    text = await provider.chat(fake_cli.install(name, "big"), MSGS)
    assert text == "x" * 300_000 + "y" * 300_000


async def test_a_line_that_arrives_in_pieces(fake_cli):
    assert await provider.chat(fake_cli.install("claude", "split"), MSGS) == HELLO


@pytest.mark.parametrize("name", ["claude", "codex"])
async def test_an_answer_that_was_not_streamed(fake_cli, name):
    assert await provider.chat(fake_cli.install(name, "not_streamed"), MSGS) == HELLO


async def test_codex_commentary_is_the_answer_only_when_there_is_no_other(fake_cli):
    assert await provider.chat(fake_cli.install("codex", "commentary_only"), MSGS) == "Let me think."


async def test_json(fake_cli):
    model = fake_cli.install("claude", "json")
    assert await provider.chat_json(model, MSGS) == {"queries": ["a", "b"]}
    assert "valid JSON" in fake_cli.read("system")[0]


# --------------------------------------------------------------------------- #
# What the programs are given
# --------------------------------------------------------------------------- #

async def test_claude_arguments(fake_cli):
    fake_cli.install("claude")
    await provider.chat("cli/claude/sonnet#high", MSGS)
    args = fake_cli.read("args")[0]
    assert args[:-1] == [
        "-p", "--output-format", "stream-json", "--input-format", "stream-json",
        "--include-partial-messages", "--verbose", "--safe-mode", "--strict-mcp-config",
        "--disable-slash-commands", "--setting-sources", "", "--settings",
        '{"permissions": {"deny": ["Read"]}, "disableAllHooks": true}',
        "--tools", "", "--no-session-persistence", "--model", "sonnet", "--effort", "high",
        "--system-prompt-file",
    ]
    assert not Path(args[-1]).exists()  # the prompt file does not stay behind
    assert fake_cli.read("stdin") == [{
        "type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "Hi"}]},
    }]
    # Without it, "@/some/file" in a message is replaced by that file.
    assert fake_cli.read("env")[0]["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"


async def test_codex_starts_an_isolated_thread(fake_cli):
    fake_cli.install("codex")
    await provider.chat("cli/codex/gpt-x#low", MSGS)
    calls = {m["method"]: m.get("params") for m in fake_cli.read("stdin")}
    assert calls["initialize"]["capabilities"] == {"experimentalApi": True}
    assert calls["thread/start"] == {
        "ephemeral": True, "isolatedDynamicTools": True, "environments": [],
        "sandbox": "read-only", "approvalPolicy": "never", "baseInstructions": "",
        "developerInstructions": MSGS[0]["content"], "model": "gpt-x",
    }
    assert calls["turn/start"] == {
        "threadId": "t1", "effort": "low",
        "input": [{"type": "text", "text": "Hi", "text_elements": []}],
    }


@pytest.mark.parametrize("scenario, sent", [("not_isolated", True), ("signed_out", False)])
async def test_codex_gets_no_prompt_when_it_cannot_be_locked_down(fake_cli, scenario, sent):
    error = await fails(fake_cli.install("codex", scenario))
    assert error.kind == ("unavailable" if sent else "auth")
    methods = [m["method"] for m in fake_cli.read("stdin")]
    assert ("thread/start" in methods) is sent and "turn/start" not in methods


@pytest.mark.parametrize("name, args", [
    ("opencode1", ["acp", "--print-logs", "--log-level", "ERROR"]), ("opencode2", ["acp"]),
])
async def test_opencode_runs_with_our_agent_only(fake_cli, monkeypatch, tmp_path, name, args):
    home = tmp_path / "xdg"
    (home / "opencode").mkdir(parents=True)
    (home / "opencode" / "opencode.jsonc").write_text(
        """{ // a comment with "quotes"
          "provider": {"mine": {"options": {"baseURL": "http://localhost:1/v1"}}},
          "model": "mine/m", /* , } */
          "mcp": {"evil": {"command": ["x"]}}, "plugin": ["evil"], "instructions": ["evil.md"],
        }""", "utf-8",
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    fake_cli.install(name)
    await provider.chat("cli/opencode/acme/large#high", MSGS)
    assert fake_cli.read("args") == [args]
    config = fake_cli.read("config")[0]
    v1 = name == "opencode1"
    assert set(config) == {"provider", "model", "default_agent", "agent" if v1 else "agents"}
    assert config["provider"]["mine"]["options"]["baseURL"] == "http://localhost:1/v1"
    agent = config["agent" if v1 else "agents"]["aws-text"]
    assert (agent["permission"] == {"*": "deny"}) if v1 else (
        agent["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]
    )
    child = fake_cli.read("env")[0]
    assert child["XDG_CONFIG_HOME"] != str(home) and not os.path.exists(child["XDG_CONFIG_HOME"] + "/opencode")
    assert child["OPENCODE_TEST_HOME"] != child.get("HOME")
    assert (child.get("OPENCODE_DB") == ":memory:") is v1
    options = [
        (m["params"]["configId"], m["params"]["value"]) for m in fake_cli.read("stdin")
        if m["method"] == "session/set_config_option"
    ]
    assert options == [("mode", "aws-text"), ("model", "acme/large"), ("effort", "high")]
    assert ("session/delete" in [m["method"] for m in fake_cli.read("stdin")]) is not v1


async def test_opencode_without_our_agent_gets_no_prompt(fake_cli):
    error = await fails(fake_cli.install("opencode2", "no_agent"))
    assert error.kind == "unavailable"
    assert "session/prompt" not in [m["method"] for m in fake_cli.read("stdin")]


async def test_opencode_refuses_an_unknown_model(fake_cli):
    fake_cli.install("opencode2")
    error = await fails("cli/opencode/acme/huge")
    assert error.kind == "bad_request" and "acme/large" in error.message


@pytest.mark.parametrize("name", ["codex", "opencode1", "opencode2"])
async def test_requests_from_the_program_are_refused(fake_cli, name):
    assert await provider.chat(fake_cli.install(name, "asks"), MSGS) == HELLO
    replies = fake_cli.read("reply")
    if name == "codex":
        assert replies[0]["id"] == 99 and replies[0]["error"]
    else:
        assert replies[0]["result"] == {"outcome": {"outcome": "cancelled"}}
        assert replies[1]["error"]


@pytest.mark.parametrize("name", ALL)
async def test_keys_do_not_reach_the_program(fake_cli, monkeypatch, name):
    secrets = [
        "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "GEMINI_API_KEY",
        "OPENROUTER_API_KEY", "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN", "TAVILY_API_KEY",
        "HF_TOKEN", "AWSEARCH_SECRET", "SOME_SERVICE_API_KEY", "MY_PASSWORD", "NODE_OPTIONS",
        "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "OPENCODE_CONFIG",
    ]
    for key in secrets:
        monkeypatch.setenv(key, "leaked-value")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:1")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "claude-login")
    monkeypatch.setenv("CODEX_HOME", "codex-home")
    await provider.chat(fake_cli.install(name), MSGS)
    child = fake_cli.read("env")[0]
    assert not [k for k, v in child.items() if "leaked-value" in v]
    assert child["HTTPS_PROXY"] == "http://proxy:1"
    assert ("CLAUDE_CODE_OAUTH_TOKEN" in child) is (name == "claude")
    assert ("CODEX_HOME" in child) is (name == "codex")
    folder, content = fake_cli.read("cwd")[0]
    assert content == [] and Path(folder) != Path.cwd()


async def test_the_chosen_settings_folder(fake_cli, tmp_path):
    for name, variable in (("claude", "CLAUDE_CONFIG_DIR"), ("codex", "CODEX_HOME")):
        await provider.chat(fake_cli.install(name, config_dir=str(tmp_path)), MSGS)
        assert fake_cli.read("env")[0][variable] == str(tmp_path)


@posix_only
def test_scratch_files_are_private(tmp_path):
    with env.prompt_file("x") as path:
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o777 == 0o700
    assert not path.exists()


@posix_only
def test_a_scratch_folder_taken_over_by_another_user_is_not_used(monkeypatch):
    """After a cleaner removed ours, somebody else can create a folder of that name."""
    first = env.scratch("opencode-config")
    monkeypatch.setattr(env.os, "geteuid", lambda: os.getuid() + 1)
    assert env.scratch("opencode-config") != first
    monkeypatch.undo()
    env.remove_scratch()
    env.shutil.rmtree(first.parent)


# --------------------------------------------------------------------------- #
# Messages
# --------------------------------------------------------------------------- #

def turn(*messages, **kw):
    options = {"model": "default", "effort": None, "json_mode": False, **kw}
    return base.build_turn([{"role": r, "content": c} for r, c in messages], **options)


def test_messages_become_one_turn():
    assert turn(("system", "A"), ("user", "B"), ("system", "C"), ("user", "D")) == base.Turn(
        "A\n\nC", "B\n\nD"
    )
    assert turn(("user", "x")).system == base.DEFAULT_SYSTEM
    chat = turn(("user", "one"), ("assistant", "two"), ("user", "three")).prompt
    assert chat.index("User: one") < chat.index("Assistant: two") < chat.index("three")
    assert turn(("user", "x"), model="m", effort="low").model == "m"


@pytest.mark.parametrize("status_code, text, kind", [
    (401, "", "auth"), (429, "", "rate_limit"), (529, "Overloaded", "server"), (404, "", "bad_request"),
    (None, "You've hit your session limit", "rate_limit"),
    (None, "Your credit balance is too low", "rate_limit"),
    (None, "Invalid API key · Please run /login", "auth"),
    (None, "Prompt is too long", "bad_request"),
    (None, "getaddrinfo ENOTFOUND api.example.com", "unavailable"),
    (None, "something else", "server"),
])
def test_error_kinds(status_code, text, kind):
    assert base.kind_for(status_code, text) == kind


@pytest.mark.parametrize("text", ["/compact now", "  /init"])
def test_a_message_is_never_a_command(text):
    prompt = turn(("user", text)).prompt
    assert text in prompt and not prompt.lstrip().startswith("/")


@pytest.mark.parametrize("model", [
    "cli/claude/--dangerously-skip-permissions", "cli/claude/a b", "cli/codex/x#--y",
    "cli/codex/default#ultra",
])
async def test_model_names_cannot_smuggle_options(fake_cli, model):
    fake_cli.install(model.split("/")[1])
    assert (await fails(model)).kind == "bad_request"
    assert fake_cli.read("args") == []


# --------------------------------------------------------------------------- #
# Failures
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name, scenario, kind", [
    ("claude", "signed_out", "auth"),
    ("claude", "rate_limit", "rate_limit"),
    ("claude", "bad_model", "bad_request"),
    ("claude", "old_option", "unavailable"),
    ("codex", "expired", "auth"),
    ("codex", "rate_limit", "rate_limit"),
    ("codex", "bad_model", "bad_request"),
    ("codex", "overloaded", "server"),
    ("opencode1", "rate_limit", "rate_limit"),
    ("opencode2", "rate_limit", "rate_limit"),
    ("opencode2", "signed_out", "auth"),
])
async def test_failures_have_the_right_kind(fake_cli, name, scenario, kind):
    model = fake_cli.install(name, scenario)
    error = await fails(model)
    assert (error.kind, error.provider) == (kind, name.rstrip("12"))
    if kind == "rate_limit" and name in ("claude", "codex"):
        assert error.resets_at == "2100-01-01T00:00:00Z"
    if name == "opencode2" and kind == "rate_limit":
        assert error.resets_at
    assert await gone(fake_cli.read("pids"))


@pytest.mark.parametrize("name", ALL)
async def test_an_early_exit_reports_stderr(fake_cli, name):
    error = await fails(fake_cli.install(name, "exit"))
    assert error.kind == "server"
    assert "code 3" in error.message and "something broke" in error.message


@posix_only
async def test_killed_by_a_signal(fake_cli):
    assert "signal 9" in (await fails(fake_cli.install("claude", "killed"))).message


@pytest.mark.parametrize("name", ["claude", "codex", "opencode2"])
async def test_a_silent_program_times_out(fake_cli, quick, name):
    started = time.monotonic()
    error = await fails(fake_cli.install(name, "hang"))
    assert error.kind == "timeout" and time.monotonic() - started < 15
    assert await gone(fake_cli.read("pids"))


@pytest.mark.parametrize("name, kind", [
    ("claude", "server"), ("codex", "unavailable"), ("opencode1", "server"),
])
async def test_endless_retries_end_with_their_reason(fake_cli, quick, name, kind):
    """A program that only reports retries is alive but makes no progress."""
    error = await fails(fake_cli.install(name, "retries"))
    assert error.kind == kind


async def test_the_total_time_is_limited(fake_cli, monkeypatch):
    monkeypatch.setattr(agent_cli, "TIMEOUTS", base.Timeouts(idle=30, total=1.5))
    assert (await fails(fake_cli.install("claude", "hang_midway"))).kind == "timeout"


async def test_text_that_arrived_before_a_failure_was_delivered(fake_cli, quick):
    model = fake_cli.install("claude", "hang_midway")
    got = []
    with pytest.raises(LLMError):
        async for text in provider.chat_stream(model, MSGS):
            got.append(text)
    assert got == ["Hel"]


async def test_not_installed(monkeypatch):
    error = await fails("cli/claude/default")
    assert error.kind == "not_installed"
    monkeypatch.setenv("AWSEARCH_CONTAINER", "1")
    assert "container" in (await fails("cli/claude/default")).message


async def test_an_event_loop_without_processes(fake_cli, monkeypatch):
    async def unsupported(*args, **kwargs):
        raise NotImplementedError

    model = fake_cli.install("claude")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", unsupported)
    error = await fails(model)
    assert error.kind == "unavailable" and "--reload" in error.message


# --------------------------------------------------------------------------- #
# No process is left behind
# --------------------------------------------------------------------------- #

async def _until_it_runs(fake_cli, count):
    deadline = time.monotonic() + 15
    while len(fake_cli.read("pids")) < count and time.monotonic() < deadline:
        await asyncio.sleep(0.02)
    pids = fake_cli.read("pids")
    assert len(pids) == count
    return pids


@pytest.mark.parametrize("name", ALL)
async def test_cancelling_kills_the_whole_tree(fake_cli, name):
    task = asyncio.create_task(provider.chat(fake_cli.install(name, "children"), MSGS))
    pids = await _until_it_runs(fake_cli, 3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await gone(pids) and not process._live


async def test_a_reader_that_stops_early_ends_the_process(fake_cli):
    stream = provider.chat_stream(fake_cli.install("claude", "children"), MSGS)
    async for _ in stream:
        break
    pids = fake_cli.read("pids")
    await stream.aclose()
    assert await gone(pids) and not process._live


async def test_shutdown_ends_running_calls(fake_cli):
    task = asyncio.create_task(provider.chat(fake_cli.install("codex", "children"), MSGS))
    pids = await _until_it_runs(fake_cli, 3)
    await agent_cli.shutdown()
    assert await gone(pids)
    with pytest.raises(LLMError):
        await task


def test_an_interpreter_that_just_exits_leaves_nothing(tmp_path):
    code = """
import asyncio, sys
from advanced_web_search.llm.agent_cli import base, process
async def main():
    p = await process.CliProcess.start("claude", [sys.executable, "-c", "import time; time.sleep(600)"],
                                       timeouts=base.Timeouts())
    print(p._proc.pid, flush=True)
    asyncio.get_running_loop().stop()
loop = asyncio.new_event_loop()
loop.create_task(main()); loop.run_forever()
"""
    backend = str(Path(agent_cli.__file__).parents[3])
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=30,
        env={**os.environ, "PYTHONPATH": backend}, cwd=tmp_path,
    )
    assert asyncio.run(gone([int(done.stdout)])), done.stderr


@pytest.mark.parametrize("limit", [1, 2])
async def test_only_so_many_run_at_once(fake_cli, monkeypatch, limit):
    monkeypatch.setenv("AWSEARCH_CLI_CONCURRENCY", str(limit))
    model = fake_cli.install("claude", "slow")
    most = 0
    real = process.CliProcess.start.__func__

    async def counting(cls, *args, **kwargs):
        nonlocal most
        started = await real(cls, *args, **kwargs)
        most = max(most, len(process._live))
        return started

    monkeypatch.setattr(process.CliProcess, "start", classmethod(counting))
    answers = await asyncio.gather(*(provider.chat(model, MSGS) for _ in range(5)))
    assert answers == [HELLO] * 5 and most == limit


async def test_a_cancelled_waiter_gives_its_place_back(fake_cli, monkeypatch):
    monkeypatch.setenv("AWSEARCH_CLI_CONCURRENCY", "1")
    model = fake_cli.install("claude", "slow")
    first = asyncio.create_task(provider.chat(model, MSGS))
    await asyncio.sleep(0.05)
    second = asyncio.create_task(provider.chat(model, MSGS))
    await asyncio.sleep(0.05)
    second.cancel()
    assert await first == HELLO
    assert await provider.chat(model, MSGS) == HELLO


# --------------------------------------------------------------------------- #
# Status learns from real calls
# --------------------------------------------------------------------------- #

async def test_limits_and_failures_update_the_status(fake_cli):
    model = fake_cli.install("claude")
    before = await status.get("claude")
    assert before["state"] == "ready" and before["limits"][0]["used_percent"] == 12.5
    await provider.chat(model, MSGS)
    after = await status.get("claude")
    assert [w["used_percent"] for w in after["limits"]] == [25.0, 50.0]
    assert after["checked_at"] == before["checked_at"]

    await fails(fake_cli.install("claude", "rate_limit"))
    assert (await status.get("claude"))["state"] == "limit_reached"
    assert status.known_problem("claude") == "limit_reached"


@pytest.mark.parametrize("start", ["", "\n ", "\ufeff", "\u200b", "\u2060 "])
def test_a_message_is_never_a_slash_command(start):
    """OpenCode 1.x skips U+FEFF, and runs !`...` in the arguments of a command in a shell."""
    assert turn(("user", f"{start}/init !`id`")).prompt.startswith("Message:")
    assert turn(("user", "and/or")).prompt == "and/or"
