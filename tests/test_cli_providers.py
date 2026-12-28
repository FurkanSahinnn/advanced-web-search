"""Finding the agent CLIs, their status and presets, the endpoints and `doctor`."""

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from advanced_web_search import cli as command_line
from advanced_web_search.api.main import create_app
from advanced_web_search.config import AGENT_ROLES
from advanced_web_search.db import database
from advanced_web_search.llm import provider, vault
from advanced_web_search.llm.agent_cli import base, discovery, presets, process, status
from advanced_web_search.llm.errors import LLMError
from advanced_web_search.llm.model_ids import CliModel, is_cli
from advanced_web_search.models.schemas import CliProviderStatus

posix_only = pytest.mark.skipif(os.name == "nt", reason="uses POSIX install folders")
_CANDIDATES = discovery.candidates  # conftest turns it off
URL = "/api/settings/cli-providers"


def program(path, *, answer="2.1.358 (Claude Code)"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho '{answer}'\n")
    path.chmod(0o755)
    return path


# --------------------------------------------------------------------------- #
# Finding them
# --------------------------------------------------------------------------- #

@pytest.fixture
def home(fresh_env, monkeypatch, tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setattr(discovery, "candidates", lambda cli: [
        (path, source) for path, source in _CANDIDATES(cli) if path.is_relative_to(tmp_path)
    ])
    return folder


@posix_only
def test_search_order(home, tmp_path):
    assert discovery.find("claude") is None
    on_path = program(tmp_path / "bin/claude")
    assert (discovery.find("claude").path, discovery.find("claude").source) == (on_path, "path")
    program(home / ".nvm/versions/node/v9.1.0/bin/claude")
    newest = program(home / ".nvm/versions/node/v22.3.0/bin/claude")
    found = discovery.find("claude")
    assert (found.path, found.source, found.argv) == (newest, "known", (str(newest),))
    native = program(home / ".local/bin/claude")
    assert discovery.find("claude").path == native
    native.chmod(0o644)  # not executable
    assert discovery.find("claude").path == newest
    custom = program(tmp_path / "elsewhere/claude")
    discovery.save_config("claude", path=str(custom))
    assert (discovery.find("claude").path, discovery.find("claude").source) == (custom, "custom")


@posix_only
def test_a_broken_custom_path_is_not_replaced_silently(home, tmp_path):
    program(tmp_path / "bin/claude")
    discovery.save_config("claude", path=str(tmp_path / "gone/claude"))
    with pytest.raises(LLMError, match="no such file"):
        discovery.find("claude")


def test_relative_path_entries_are_skipped(monkeypatch):
    monkeypatch.setenv("PATH", os.pathsep.join([".", "bin", ""]))
    assert discovery._on_path("claude") == []


@pytest.mark.parametrize("path", [
    "claude", "./claude", "/bin/sh", "/tmp/claude.cmd", "/tmp/claude\0", "//server/share/claude",
    "\\\\server\\share\\claude.exe", "/no/such/claude", "/tmp",
])
def test_unusable_custom_paths(path):
    with pytest.raises(LLMError) as info:
        discovery.check_path("claude", path)
    assert info.value.kind == "bad_request"


@pytest.mark.parametrize("raw", ["/\\server\\share\\claude.exe", "\\/server/share/claude.exe"])
def test_network_paths_with_mixed_slashes(raw):
    """Windows takes these as \\\\server\\share too."""
    with pytest.raises(LLMError, match="Network paths"):
        discovery._absolute("claude", raw)


@posix_only
def test_programs_and_settings_of_other_users_are_refused(tmp_path, monkeypatch):
    """The API has no login: another local user must not choose what runs as us."""
    path = program(tmp_path / "claude")
    folder = tmp_path / "config"
    folder.mkdir()
    link = tmp_path / "link/claude"
    link.parent.mkdir()
    link.symlink_to(path)
    for good in (path, link):
        assert discovery.check_path("claude", str(good)) == good
    assert discovery.check_config_dir("codex", str(folder)) == folder

    folder.chmod(0o1777)  # like /tmp
    with pytest.raises(LLMError, match="can write to it"):
        discovery.check_config_dir("codex", str(folder))

    monkeypatch.setattr(discovery.os, "geteuid", lambda: os.getuid() + 1)
    monkeypatch.setattr(discovery.Path, "lstat", lambda self: SimpleNamespace(st_uid=os.getuid() + 7))
    for check, target in ((discovery.check_path, path), (discovery.check_config_dir, folder)):
        with pytest.raises(LLMError, match="another user"):
            check("codex" if target == folder else "claude", str(target))
    monkeypatch.setattr(discovery, "candidates", lambda cli: [(path, "known")])
    assert discovery.check_path("claude", str(path)) == path  # used without being typed in


@posix_only
def test_node_is_not_taken_from_the_current_folder(tmp_path, monkeypatch):
    program(tmp_path / "bin/node")
    real = program(tmp_path / "real/node")
    script = tmp_path / "pkg/codex.js"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(["bin", "", str(real.parent)]))
    assert discovery._launcher("codex", script) == (str(real), str(script))
    monkeypatch.setenv("PATH", "bin")
    with pytest.raises(LLMError, match="Node.js"):
        discovery._launcher("codex", script)


@pytest.mark.parametrize("cli, output, version", [
    ("claude", "2.1.358 (Claude Code)", "2.1.358"),
    ("codex", "WARNING: something\ncodex-cli 0.180.0", "0.180.0"),
    ("opencode", "1.19.6", "1.19.6"),
    ("opencode", "opencode v2.6.7", "2.6.7"),
    ("claude", "codex-cli 0.180.0", None),
    ("codex", "2.1.358 (Claude Code)", None),
    ("opencode", "node v22.1.0", None),
    ("claude", "hello", None),
])
def test_a_program_has_to_identify_itself(cli, output, version):
    assert discovery._identify(cli, output) == version


# --------------------------------------------------------------------------- #
# Status
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name, scenario, state", [
    ("claude", "ok", "ready"),
    ("claude", "signed_out", "signed_out"),
    ("claude", "token_login", "ready"),
    ("claude", "full", "limit_reached"),
    ("claude", "no_usage", "ready"),
    ("claude", "exit", "error"),
    ("claude", "impostor", "error"),
    ("codex", "ok", "ready"),
    ("codex", "signed_out", "signed_out"),
    ("codex", "own_provider", "ready"),
    ("codex", "full", "limit_reached"),
    ("opencode1", "ok", "ready"),
    ("opencode2", "ok", "ready"),
    ("opencode2", "no_models", "signed_out"),
    ("opencode2", "no_agent", "error"),
])
async def test_states(fresh_env, fake_cli, name, scenario, state):
    fake_cli.install(name, scenario)
    found = await status.get(name.rstrip("12"))
    CliProviderStatus(**found)
    assert found["state"] == state and bool(found["error"]) == (state == "error")
    assert found["checked_at"] and found["login_command"] and found["install_command"]
    # Nobody was asked anything.
    sent = json.dumps(fake_cli.read("stdin"))
    assert '"type": "user"' not in sent and "turn/start" not in sent and "session/prompt" not in sent
    assert not process._live


async def test_claude_details(fresh_env, fake_cli):
    fake_cli.install("claude")
    found = await status.get("claude")
    assert (found["account"], found["plan"]) == ("user@example.com", "Claude Max")
    assert found["version"] == "2.1.358"
    assert [(m["id"], m["is_default"]) for m in found["models"]] == [
        ("opus", True), ("sonnet", False), ("haiku", False)
    ]
    assert found["limits"][0] == {
        "id": "five_hour", "label": "5 hours", "used_percent": 12.5,
        "resets_at": "2100-01-01T00:00:00Z",
    }
    assert "PRIVATE" not in json.dumps(found)


async def test_codex_details(fresh_env, fake_cli):
    fake_cli.install("codex")
    found = await status.get("codex")
    assert (found["account"], found["plan"]) == ("user@example.com", "ChatGPT Plus")
    assert [m["id"] for m in found["models"]] == ["big", "old", "daily", "tiny"]  # both pages
    assert found["models"][0]["efforts"] == ["low", "medium", "high"]  # no "ultra"
    assert [w["id"] for w in found["limits"]] == ["five_hour", "seven_day"]


async def test_an_old_codex_is_refused_before_it_is_started(fresh_env, fake_cli, monkeypatch):
    async def old(installed):
        return "0.178.0"

    fake_cli.install("codex")
    monkeypatch.setattr(discovery, "version", old)
    found = await status.get("codex")
    assert found["state"] == "error" and "npm install" in found["error"]
    assert fake_cli.read("args") == []


async def test_a_container_cannot_reach_the_host(fresh_env, monkeypatch):
    assert (await status.get("claude"))["state"] == "not_installed"
    monkeypatch.setenv("AWSEARCH_CONTAINER", "1")
    found = await status.get("claude", refresh=True)
    assert found["state"] == "unreachable" and "container" in found["error"]
    assert (await provider.llm_status()).note is None


async def test_probes_are_shared_and_cached(fresh_env, fake_cli, monkeypatch):
    fake_cli.install("claude")
    await asyncio.gather(*(status.get("claude") for _ in range(4)))
    await status.get("claude")
    assert len(fake_cli.read("args")) == 1
    await status.get("claude", refresh=True)
    assert len(fake_cli.read("args")) == 2
    status._records["claude"] = replace(status._records["claude"], at=-1e9)  # outdated
    await status.get("claude")
    assert len(fake_cli.read("args")) == 3


async def test_a_slow_probe_answers_checking_first(fresh_env, fake_cli):
    fake_cli.install("claude")
    assert (await status.get("claude", wait=0.0))["state"] == "checking"
    assert (await status.get("claude"))["state"] == "ready"
    assert len(fake_cli.read("args")) == 1  # the same probe


async def test_a_hanging_probe_ends(fresh_env, fake_cli, monkeypatch):
    monkeypatch.setattr(status, "PROBE_BUDGET", 1.5)
    fake_cli.install("claude", "hang")
    assert (await status.get("claude"))["state"] == "error"
    assert not process._live


async def test_a_window_that_was_reset_is_empty_again(fresh_env):
    windows = (base.LimitWindow("five_hour", "5 hours", 100.0, "2001-01-01T00:00:00Z"),)
    assert status._current(windows)[0].used_percent == 0.0


# --------------------------------------------------------------------------- #
# Presets and escalation
# --------------------------------------------------------------------------- #

CODEX_MODELS = (
    base.Model("big", "Big", ("low", "medium", "high"), is_default=True,
               description="Our most capable model."),
    base.Model("old", "Old", ("low",), description="Legacy fast and affordable model."),
    base.Model("daily", "Daily", ("low", "medium"), description="Fast, go-to model for everyday work."),
    base.Model("tiny", "Tiny", ("low",), description="Fast and affordable model for easier tasks."),
)


@pytest.mark.parametrize("cli, models", [
    ("claude", ()), ("claude", presets.CLAUDE_FALLBACK), ("codex", ()), ("codex", CODEX_MODELS),
    ("codex", CODEX_MODELS[:1]), ("opencode", ()), ("opencode", (base.Model("a/b", "B"),)),
])
def test_every_preset_names_a_model_for_every_role(cli, models):
    found = presets.role_presets(cli, models)
    assert tuple(found) == presets.PRESETS
    for roles in found.values():
        assert set(roles) == set(AGENT_ROLES)
        assert all(is_cli(m) for m in roles.values())


def test_presets_use_what_the_cli_offers():
    claude = presets.role_presets("claude", ())
    assert claude["balanced"]["synthesizer"] == "cli/claude/opus#medium"
    assert claude["economical"]["planner"] == "cli/claude/haiku#low"
    codex = presets.role_presets("codex", CODEX_MODELS)
    assert codex["balanced"]["planner"] == "cli/codex/tiny#low"  # it has no "medium"
    assert codex["balanced"]["verifier"] == "cli/codex/daily#medium"
    assert codex["best"]["synthesizer"] == "cli/codex/big#high"
    assert set(presets.role_presets("opencode", CODEX_MODELS)["best"].values()) == {
        "cli/opencode/default"
    }


@pytest.mark.parametrize("current, better", [
    (CliModel("claude", "haiku", "low"), CliModel("claude", "sonnet", "low")),
    (CliModel("claude", "claude-sonnet-5-6", None), CliModel("claude", "opus", None)),
    (CliModel("claude", "opus", "high"), None),
    (CliModel("claude", "default", None), None),
    (CliModel("claude", "fable", None), None),
    (CliModel("codex", "tiny", "low"), CliModel("codex", "daily", "low")),
    (CliModel("codex", "big", None), None),
    (CliModel("codex", "old", None), None),
    (CliModel("opencode", "acme/small", None), None),
])
def test_stronger(current, better):
    models = CODEX_MODELS if current.cli == "codex" else ()
    assert presets.stronger(current, models) == better


def test_escalate_uses_it(fresh_env):
    vault.set_active_llm("cli", "claude", "haiku", "low")
    assert provider.escalate("verifier") == "cli/claude/sonnet#low"
    vault.set_active_llm("cli", "codex", "tiny")
    assert provider.escalate("verifier") == "cli/codex/tiny"  # its models are not known yet


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #

@pytest.fixture
def client(fresh_env):
    with TestClient(create_app()) as c:
        yield c


def test_list_and_refresh(client, fake_cli):
    fake_cli.install("claude")
    listed = client.get(URL, params={"refresh": True}).json()
    assert [(c["id"], c["state"]) for c in listed] == [
        ("claude", "ready"), ("codex", "not_installed"), ("opencode", "not_installed"),
    ]
    assert client.post(f"{URL}/claude/refresh").json()["state"] == "ready"
    assert client.post(f"{URL}/other/refresh").status_code == 422


def test_the_settings_page_starts_no_program(client, fake_cli):
    fake_cli.install("claude")
    client.patch("/api/settings", json={"active_llm": {"kind": "cli", "provider": "claude"}})
    llm = client.get("/api/settings").json()["llm"]
    assert (llm["mode"], llm["note"]) == ("cli", None)
    assert fake_cli.read("args") == []


def test_the_settings_page_names_a_known_problem(client, fake_cli):
    client.patch("/api/settings", json={"active_llm": {"kind": "cli", "provider": "codex"}})
    assert client.get("/api/settings").json()["llm"]["note"] == "cli_not_installed"
    fake_cli.install("codex", "signed_out")
    client.post(f"{URL}/codex/refresh")
    assert client.get("/api/settings").json()["llm"]["note"] == "cli_signed_out"


@posix_only
def test_custom_path_and_settings_folder(client, tmp_path):
    good = program(tmp_path / "claude")
    config = tmp_path / "config"
    config.mkdir()
    saved = client.patch(f"{URL}/claude", json={"path": str(good), "config_dir": str(config)})
    assert saved.status_code == 200
    out = saved.json()
    assert (out["custom_path"], out["config_dir"]) == (str(good), str(config))
    assert (out["path"], out["path_source"]) == (str(good), "custom")

    impostor = program(tmp_path / "other/claude", answer="hello 1.2.3")
    for body in ({"path": str(impostor)}, {"path": "/bin/sh"}, {"config_dir": str(good)}):
        refused = client.patch(f"{URL}/claude", json=body)
        assert refused.status_code == 422 and isinstance(refused.json()["detail"], str)
    assert discovery.saved_config("claude")["path"] == str(good)

    out = client.patch(f"{URL}/claude", json={"path": None}).json()
    assert (out["custom_path"], out["config_dir"]) == (None, str(config))


def test_the_test_button(client, fake_cli):
    fake_cli.install("claude")
    out = client.post(f"{URL}/claude/test", json={"model": "haiku", "effort": "low"}).json()
    assert out["ok"] and out["sample"].startswith("Hello") and out["kind"] is None
    assert fake_cli.read("args")[0][-6:-2] == ["--model", "haiku", "--effort", "low"]
    fake_cli.install("claude", "signed_out")
    out = client.post(f"{URL}/claude/test").json()
    assert (out["ok"], out["kind"]) == (False, "auth")
    assert client.post(f"{URL}/claude/test", json={"model": "a#b"}).status_code == 422


def test_the_test_button_gives_up(client, fake_cli, monkeypatch):
    monkeypatch.setattr(provider, "_CLI_PROBE_TIMEOUT", 1.0)
    fake_cli.install("claude", "hang")
    out = client.post(f"{URL}/claude/test").json()
    assert (out["ok"], out["kind"]) == (False, "timeout")
    assert not process._live


# --------------------------------------------------------------------------- #
# doctor
# --------------------------------------------------------------------------- #

@pytest.fixture
def no_other_llm(fresh_env, monkeypatch):
    async def _no_ollama():
        return []

    monkeypatch.setattr(provider, "ollama_models", _no_ollama)
    for name in (*vault.CLOUD_ENV.values(), "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    vault.lock()


def test_doctor(no_other_llm, fake_cli, capsys):
    fake_cli.install("claude")
    assert command_line.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "Claude Code 2.1.358: ready" in out and "12.5% used" in out
    assert "Codex: not installed" in out and "npm install -g @openai/codex" in out


def test_doctor_does_not_name_a_model_nobody_chose(no_other_llm, fake_cli, capsys):
    fake_cli.install("claude")
    command_line.main(["doctor"])
    assert "Selected model: none yet" in capsys.readouterr().out

    vault.set_active_llm("ollama", model="qwen3:4b")
    command_line.main(["doctor"])
    assert "Selected model: ollama_chat/qwen3:4b (cannot be used right now)" in capsys.readouterr().out


def test_doctor_without_any_model(no_other_llm, fake_cli, capsys):
    fake_cli.install("claude", "signed_out")
    assert command_line.main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "claude auth login" in out and "No usable language model" in out


@pytest.mark.parametrize("works", [True, False])
def test_doctor_says_when_sources_are_searched_by_words_only(no_other_llm, monkeypatch, capsys, works):
    monkeypatch.setattr(database, "_vec_available", works)
    command_line.main(["doctor"])
    assert ("by words only" in capsys.readouterr().out) is not works


def test_doctor_json_never_shows_a_key(no_other_llm, monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-very-secret-value")
    assert command_line.main(["doctor", "--json"]) == 0
    out = capsys.readouterr().out
    report = json.loads(out)
    assert report["ok"] and report["keys"]["available"] == ["openai"]
    assert "very-secret" not in out
    assert Path(report["data_dir"]).is_dir()
