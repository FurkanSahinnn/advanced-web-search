"""PATCH/GET /api/settings: overrides, clearing with null, validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from advanced_web_search.api.main import create_app
from advanced_web_search.config import AGENT_ROLES, CLOUD_DEFAULTS
from advanced_web_search.db import repositories
from advanced_web_search.llm import provider, vault


@pytest.fixture
def client(fresh_env, monkeypatch):
    for env in (*vault.CLOUD_ENV.values(), "GOOGLE_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    vault.lock()

    async def _no_ollama():
        return []

    monkeypatch.setattr(provider, "ollama_models", _no_ollama)
    with TestClient(create_app()) as c:
        yield c


def patch(client, **body):
    r = client.patch("/api/settings", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def overrides(payload):
    return {k: v for k, v in payload["model_map"].items() if v is not None}


def test_model_map_holds_only_what_the_user_chose(client):
    out = client.get("/api/settings").json()
    assert overrides(out) == {}
    assert out["llm"]["default_model"] == CLOUD_DEFAULTS["openai"]
    assert set(out["llm"]["effective_models"].values()) == {CLOUD_DEFAULTS["openai"]}


def test_saving_one_role_does_not_pin_the_others(client):
    out = patch(client, model_map={"verifier": "openai/gpt-x"})
    assert overrides(out) == {"verifier": "openai/gpt-x"}

    # Switching the backend must still move every role without an override.
    out = patch(client, active_llm={"kind": "cloud", "provider": "groq"})
    effective = out["llm"]["effective_models"]
    assert effective["verifier"] == "openai/gpt-x"
    assert {effective[r] for r in AGENT_ROLES if r != "verifier"} == {CLOUD_DEFAULTS["groq"]}


def test_role_overrides_are_merged_and_cleared(client):
    patch(client, model_map={"planner": "openai/a", "verifier": "openai/b"})
    assert overrides(patch(client, model_map={"planner": None})) == {"verifier": "openai/b"}
    assert overrides(patch(client, model_map={"verifier": "  "})) == {}
    patch(client, model_map={"planner": "openai/a"})
    assert overrides(patch(client, model_map=None)) == {}


def test_roles_pinned_by_the_old_settings_page_are_released_once(client):
    pinned = dict.fromkeys(AGENT_ROLES, "openai/gpt-4o-mini")
    repositories.set_setting("model_map", pinned)
    repositories.delete_setting("migration:unpin_roles_v1")
    assert overrides(client.get("/api/settings").json()) == {}
    # The same choice made on purpose afterwards is kept.
    assert overrides(patch(client, model_map=pinned)) == pinned
    assert overrides(client.get("/api/settings").json()) == pinned


def test_the_role_migration_runs_when_the_app_starts(client):
    # Not in the first run that asks for its model: that is on the event loop, where a
    # write waits forever for a checkpoint that the same event loop has to commit.
    assert repositories.get_setting("migration:unpin_roles_v1") is True


def test_the_migration_leaves_a_mixed_map_alone(client):
    mixed = dict.fromkeys(AGENT_ROLES, "openai/gpt-4o-mini") | {"verifier": "openai/other"}
    repositories.set_setting("model_map", mixed)
    repositories.delete_setting("migration:unpin_roles_v1")
    assert overrides(client.get("/api/settings").json()) == mixed


def test_null_restores_the_default_and_absent_changes_nothing(client):
    default = client.get("/api/settings").json()
    patch(client, max_subtopics=7, depth="deep", require_approval=False,
          custom_base_url="http://box/v1", custom_model="m1")
    out = patch(client, max_subtopics=None)
    assert out["max_subtopics"] == default["max_subtopics"]
    assert out["depth"] == "deep" and out["require_approval"] is False

    out = patch(client, depth=None, require_approval=None, custom_model=None)
    assert out["depth"] == default["depth"]
    assert out["require_approval"] == default["require_approval"]
    assert out["custom_endpoint"]["base_url"] == "http://box/v1"
    assert out["custom_endpoint"]["model"] is None


def test_a_cli_can_be_selected(client):
    chosen = {"kind": "cli", "provider": "claude", "model": "sonnet", "effort": "high"}
    out = patch(client, active_llm=chosen)
    assert out["active_llm"] == chosen
    assert (out["llm"]["mode"], out["llm"]["active_provider"]) == ("cli", "claude")
    assert out["llm"]["default_model"] == "cli/claude/sonnet#high"
    assert patch(client, active_llm=None)["active_llm"]["kind"] == "auto"


@pytest.mark.parametrize("body", [
    {"depth": "bottomless"},
    {"max_subtopics": 0},
    {"keep_threshold": 7},
    {"active_llm": {"kind": "magic"}},
    {"active_llm": {"kind": "cli", "provider": "openai"}},
    {"active_llm": {"kind": "cloud", "provider": "claude"}},
    {"model_map": {"planner": "cli/claude"}},
])
def test_invalid_values_are_refused_and_nothing_is_stored(client, body):
    before = client.get("/api/settings").json()
    assert client.patch("/api/settings", json={"query_variants": 2, **body}).status_code == 422
    after = client.get("/api/settings").json()
    for key in ("depth", "max_subtopics", "keep_threshold", "active_llm", "model_map", "query_variants"):
        assert after[key] == before[key]


def test_unknown_depth_is_refused_when_creating_work(client):
    body = {"title": "t", "root_query": "q", "depth": "bottomless"}
    assert client.post("/api/projects", json=body).status_code == 422
    body = {"mode": "search", "query": "q", "depth": "bottomless"}
    assert client.post("/api/repo/searches", json=body).status_code == 422


def test_test_llm_reports_a_cli_that_cannot_run(client):
    out = client.post("/api/settings/test-llm", json={"model": "cli/claude/default"}).json()
    assert (out["ok"], out["kind"], out["provider"]) == (False, "not_installed", "claude")
