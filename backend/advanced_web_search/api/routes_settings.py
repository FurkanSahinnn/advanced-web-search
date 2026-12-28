"""Settings + provider/hardware/LLM status endpoints."""

from __future__ import annotations

import asyncio
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import CLOUD_DEFAULTS, DEFAULT_SCORE_WEIGHTS, DEPTH_PRESETS, get_settings
from ..db import repositories
from ..llm import agent_cli, vault
from ..llm import provider as llm_provider
from ..llm.errors import LLMError
from ..llm.hardware import hardware_info
from ..llm.model_ids import format_cli
from ..llm.provider import llm_status, role_overrides
from ..models.schemas import (
    ActiveLLM,
    CliProviderStatus,
    CliProviderUpdate,
    CliTestBody,
    CustomEndpoint,
    LLMStatus,
    ModelMap,
    ProviderStatus,
    ScoreWeights,
    SettingsOut,
    SettingsUpdate,
    VaultStatus,
)
from ..sources.registry import all_providers

router = APIRouter(tags=["settings"])


class TestLLMBody(BaseModel):
    role: Optional[str] = None
    model: Optional[str] = None  # test THIS exact model id (e.g. the unsaved draft)


@router.post("/settings/test-llm")
async def test_llm_endpoint(body: Optional[TestLLMBody] = None) -> dict:
    """Run a tiny completion to confirm the configured LLM actually responds.

    If ``model`` is given, that exact model id is tested directly (so the UI can
    test an UNSAVED draft model the user just typed); otherwise the saved/effective
    model for ``role`` is tested. Never raises: any failure is reported as
    ``ok: false`` + an error message and kind.
    """
    role = (body.role if body else None) or "planner"
    target = ((body.model if body else None) or "").strip() or role
    model = await asyncio.to_thread(llm_provider.resolve, target)
    result = await llm_provider.probe_model(model)
    return {**result, "provider": llm_provider.provider_label(model) or None, "model": model}


def _build_providers(llm: LLMStatus) -> list[ProviderStatus]:
    """Compose the provider-status list (sources + cloud LLM providers + ollama)."""
    out: list[ProviderStatus] = []

    # Source providers (web / academic).
    for p in all_providers():
        try:
            available = bool(p.enabled())
        except Exception:
            available = False
        out.append(
            ProviderStatus(
                name=p.name,
                kind=p.kind,  # "web" | "academic"
                available=available,
                requires_key=bool(getattr(p, "requires_key", False)),
            )
        )

    # Cloud LLM providers — availability + (non-secret) key status from the vault.
    available_cloud = set(vault.available_cloud_providers())
    for name in CLOUD_DEFAULTS:
        ks = vault.key_status(name)
        out.append(
            ProviderStatus(
                name=name,
                kind="cloud",
                available=name in available_cloud,
                requires_key=True,
                key_set=ks["key_set"],
                key_source=ks["key_source"],
                key_hint=ks["key_hint"],
            )
        )

    # Local Ollama.
    out.append(
        ProviderStatus(
            name="ollama",
            kind="local",
            available=bool(llm.ollama_available),
            requires_key=False,
            note="Install from https://ollama.com for offline LLM." if not llm.ollama_available else None,
        )
    )
    return out


def _runtime_cfg() -> dict:
    """Read all vault + LLM-routing overrides in one worker thread (DB reads)."""
    return {
        "vault": {
            "configured": vault.is_configured(),
            "unlocked": vault.is_unlocked(),
            "providers": vault.cloud_providers_with_keys(),
        },
        "active_llm": vault.current_active_llm(),
        "custom_endpoint": vault.current_custom_endpoint(),
        "custom_key_set": vault.has_custom_key(),
        "github_key_set": vault.has_github_key(),
        "ollama_base_url": vault.current_ollama_base_url(),
        "local_model": vault.current_local_model(),
    }


async def _settings_payload() -> SettingsOut:
    settings = get_settings()

    (
        overrides,
        stored_weights,
        stored_require_approval,
        stored_use_local_llm,
        stored_keep_threshold,
        stored_max_subtopics,
        stored_results_per_source,
        stored_depth,
        stored_max_research_rounds,
        stored_gap_min_sources,
        stored_query_variants,
        stored_snowball_top_k,
    ) = await asyncio.gather(
        asyncio.to_thread(role_overrides),
        asyncio.to_thread(repositories.get_setting, "weights"),
        asyncio.to_thread(repositories.get_setting, "require_approval"),
        asyncio.to_thread(repositories.get_setting, "use_local_llm"),
        asyncio.to_thread(repositories.get_setting, "keep_threshold"),
        asyncio.to_thread(repositories.get_setting, "max_subtopics"),
        asyncio.to_thread(repositories.get_setting, "results_per_source"),
        asyncio.to_thread(repositories.get_setting, "depth"),
        asyncio.to_thread(repositories.get_setting, "max_research_rounds"),
        asyncio.to_thread(repositories.get_setting, "gap_min_sources"),
        asyncio.to_thread(repositories.get_setting, "query_variants"),
        asyncio.to_thread(repositories.get_setting, "snowball_top_k"),
    )

    weights = ScoreWeights(**(stored_weights or DEFAULT_SCORE_WEIGHTS))

    require_approval = (
        settings.require_approval if stored_require_approval is None else bool(stored_require_approval)
    )
    use_local_llm = (
        settings.use_local_llm if stored_use_local_llm is None else bool(stored_use_local_llm)
    )
    keep_threshold = (
        settings.keep_threshold if stored_keep_threshold is None else float(stored_keep_threshold)
    )
    max_subtopics = int(stored_max_subtopics) if stored_max_subtopics else settings.max_subtopics
    results_per_source = (
        int(stored_results_per_source) if stored_results_per_source else settings.results_per_source
    )

    depth = stored_depth or settings.depth
    max_research_rounds = (
        int(stored_max_research_rounds) if stored_max_research_rounds is not None
        else settings.max_research_rounds
    )
    gap_min_sources = (
        int(stored_gap_min_sources) if stored_gap_min_sources is not None
        else settings.gap_min_sources
    )
    query_variants = (
        int(stored_query_variants) if stored_query_variants is not None
        else settings.query_variants
    )
    snowball_top_k = (
        int(stored_snowball_top_k) if stored_snowball_top_k is not None
        else settings.snowball_top_k
    )

    hw = await asyncio.to_thread(hardware_info)
    llm = await llm_status()
    # _build_providers does synchronous DB-backed vault reads (key_status); keep
    # them off the event loop like the rest of the payload assembly.
    providers = await asyncio.to_thread(_build_providers, llm)
    cfg = await asyncio.to_thread(_runtime_cfg)

    ce = cfg["custom_endpoint"]
    return SettingsOut(
        model_map=ModelMap(**overrides),
        weights=weights,
        require_approval=require_approval,
        use_local_llm=use_local_llm,
        keep_threshold=keep_threshold,
        max_subtopics=max_subtopics,
        results_per_source=results_per_source,
        depth=depth,
        max_research_rounds=max_research_rounds,
        gap_min_sources=gap_min_sources,
        query_variants=query_variants,
        snowball_top_k=snowball_top_k,
        depth_presets=dict(DEPTH_PRESETS),
        hardware=hw,
        llm=llm,
        providers=providers,
        vault=VaultStatus(**cfg["vault"]),
        active_llm=ActiveLLM(**cfg["active_llm"]),
        custom_endpoint=CustomEndpoint(
            base_url=ce.get("base_url") or None,
            model=ce.get("model") or None,
            key_set=cfg["custom_key_set"],
        ),
        ollama_base_url=cfg["ollama_base_url"],
        local_model=cfg["local_model"],
        cloud_defaults=dict(CLOUD_DEFAULTS),
        github_key_set=cfg["github_key_set"],
    )


@router.get("/settings", response_model=SettingsOut)
async def get_settings_endpoint() -> SettingsOut:
    return await _settings_payload()


# Settings stored as-is under their own name; null deletes the row, which brings
# back the built-in/env default.
_PLAIN_SETTINGS = (
    "require_approval", "use_local_llm", "keep_threshold", "max_subtopics",
    "results_per_source", "depth", "max_research_rounds", "gap_min_sources",
    "query_variants", "snowball_top_k",
)


def _merge_role_overrides(update: Optional[ModelMap]) -> None:
    """Apply a partial role map: null clears a role, absent roles stay as they are."""
    merged = role_overrides() if update is not None else {}
    for role in update.model_fields_set if update is not None else ():
        model = (getattr(update, role) or "").strip()
        if model:
            merged[role] = model
        else:
            merged.pop(role, None)
    if merged:
        repositories.set_setting("model_map", merged)
    else:
        repositories.delete_setting("model_map")


def _apply_settings(body: SettingsUpdate) -> None:
    sent = body.model_fields_set
    for key in _PLAIN_SETTINGS:
        if key not in sent:
            continue
        value = getattr(body, key)
        if value is None:
            repositories.delete_setting(key)
        else:
            repositories.set_setting(key, value)
    if "weights" in sent:
        if body.weights is None:
            repositories.delete_setting("weights")
        else:
            repositories.set_setting("weights", body.weights.model_dump())
    if "model_map" in sent:
        _merge_role_overrides(body.model_map)

    # LLM provider/endpoint config (non-secret). API keys never travel here —
    # they go through the dedicated /settings/provider-key vault route.
    if "active_llm" in sent:
        vault.set_active_llm(**(body.active_llm or ActiveLLM()).model_dump())
    if "ollama_base_url" in sent:
        vault.set_ollama_base_url(body.ollama_base_url)
    if "local_model" in sent:
        vault.set_local_model(body.local_model)
    if sent & {"custom_base_url", "custom_model"}:
        cur = vault.current_custom_endpoint()
        vault.set_custom_endpoint(
            body.custom_base_url if "custom_base_url" in sent else cur["base_url"],
            body.custom_model if "custom_model" in sent else cur["model"],
        )


@router.patch("/settings", response_model=SettingsOut)
async def update_settings_endpoint(body: SettingsUpdate) -> SettingsOut:
    await asyncio.to_thread(_apply_settings, body)
    return await _settings_payload()


# --------------------------------------------------------------------------- #
# Agent CLIs installed on this computer (claude / codex / opencode)
# --------------------------------------------------------------------------- #

CliId = Literal["claude", "codex", "opencode"]

# Probing takes seconds; the page shows "checking" and asks again meanwhile.
_CLI_LIST_WAIT = 1.5


@router.get("/settings/cli-providers", response_model=list[CliProviderStatus])
async def list_cli_providers(refresh: bool = False) -> list[dict]:
    """Status of all three CLIs, cached. Asks no model anything, so it is free."""
    return await agent_cli.status.get_all(
        refresh=refresh, wait=None if refresh else _CLI_LIST_WAIT
    )


@router.post("/settings/cli-providers/{cli}/refresh", response_model=CliProviderStatus)
async def refresh_cli_provider(cli: CliId) -> dict:
    return await agent_cli.status.get(cli, refresh=True)


@router.patch("/settings/cli-providers/{cli}", response_model=CliProviderStatus)
async def update_cli_provider(cli: CliId, body: CliProviderUpdate) -> dict:
    """Use another executable or settings folder. 422 when it is not usable."""
    try:
        await agent_cli.configure(cli, **body.model_dump(exclude_unset=True))
    except LLMError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    return await agent_cli.status.get(cli, refresh=True)


@router.post("/settings/cli-providers/{cli}/test")
async def test_cli_provider(cli: CliId, body: Optional[CliTestBody] = None) -> dict:
    """One tiny real prompt with a model/effort that need not be saved yet."""
    model = ((body.model if body else None) or "").strip()
    effort = ((body.effort if body else None) or "").strip()
    try:
        target = format_cli(cli, model or None, effort or None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await llm_provider.probe_model(target)


# --------------------------------------------------------------------------- #
# Encrypted API-key vault + per-provider key management + live validation
# --------------------------------------------------------------------------- #

class VaultSetupBody(BaseModel):
    master_password: str


class VaultUnlockBody(BaseModel):
    master_password: str


class VaultChangeBody(BaseModel):
    old_password: str
    new_password: str


class VaultResetBody(BaseModel):
    # An explicit confirmation is required so a blind cross-site POST (which
    # can't read our response but could still trigger the side effect) can't
    # silently wipe the vault. The forgot-password flow stays password-free.
    confirm: bool = False


# Only these names may be used as vault secret keys (cloud providers + custom +
# the GitHub token for repo discovery). "github" is NOT an LLM provider, so it
# skips live LLM validation below (like "custom").
_ALLOWED_KEY_NAMES = set(vault.CLOUD_ENV) | {"custom", "github"}
# Non-LLM secret names that must not go through cloud-key validation.
_NON_LLM_KEY_NAMES = {"custom", "github"}


class ProviderKeyBody(BaseModel):
    provider: str          # cloud name (anthropic…openrouter) or "custom"
    key: str
    verify: bool = True     # live-validate cloud keys before storing


class ValidateKeyBody(BaseModel):
    provider: str
    key: str


class TestEndpointBody(BaseModel):
    base_url: str
    model: str
    api_key: Optional[str] = None


@router.get("/settings/vault")
async def vault_status_endpoint() -> dict:
    return (await asyncio.to_thread(_runtime_cfg))["vault"]


@router.post("/settings/vault/setup")
async def vault_setup_endpoint(body: VaultSetupBody) -> dict:
    """Set the master password the first time (auto-unlocks on success)."""
    return await asyncio.to_thread(vault.setup, body.master_password)


@router.post("/settings/vault/unlock")
async def vault_unlock_endpoint(body: VaultUnlockBody) -> dict:
    return await asyncio.to_thread(vault.unlock, body.master_password)


@router.post("/settings/vault/lock")
async def vault_lock_endpoint() -> dict:
    await asyncio.to_thread(vault.lock)
    return {"ok": True}


@router.post("/settings/vault/change-password")
async def vault_change_endpoint(body: VaultChangeBody) -> dict:
    return await asyncio.to_thread(vault.change_password, body.old_password, body.new_password)


@router.post("/settings/vault/reset")
async def vault_reset_endpoint(body: VaultResetBody) -> dict:
    """Forgot-password escape hatch: wipe the vault and all stored keys."""
    if not body.confirm:
        return {"ok": False, "error": "confirmation required"}
    await asyncio.to_thread(vault.reset)
    return {"ok": True}


@router.put("/settings/provider-key")
async def set_provider_key_endpoint(body: ProviderKeyBody) -> dict:
    """Validate (optionally) then encrypt-and-store a provider/custom key.

    Requires an unlocked vault. For cloud providers, a failed live validation
    aborts the store so a known-bad key is never persisted.
    """
    provider = (body.provider or "").strip()
    key = (body.key or "").strip()
    if provider not in _ALLOWED_KEY_NAMES:
        return {"ok": False, "stored": False, "validation": None, "error": "unknown provider"}
    validation = None
    if body.verify and provider not in _NON_LLM_KEY_NAMES:
        validation = await llm_provider.validate_key(provider, key)
        if not validation.get("ok"):
            return {
                "ok": False,
                "stored": False,
                "validation": validation,
                "error": validation.get("error"),
            }
    res = await asyncio.to_thread(vault.set_key, provider, key)
    return {
        "ok": bool(res.get("ok")),
        "stored": bool(res.get("ok")),
        "validation": validation,
        "error": res.get("error"),
    }


@router.delete("/settings/provider-key/{provider}")
async def delete_provider_key_endpoint(provider: str) -> dict:
    if provider not in _ALLOWED_KEY_NAMES:
        return {"ok": False, "error": "unknown provider"}
    return await asyncio.to_thread(vault.delete_key, provider)


@router.post("/settings/validate-key")
async def validate_key_endpoint(body: ValidateKeyBody) -> dict:
    """Live-test a candidate cloud key WITHOUT storing it (the Verify button)."""
    return await llm_provider.validate_key((body.provider or "").strip(), (body.key or "").strip())


@router.post("/settings/test-endpoint")
async def test_endpoint_endpoint(body: TestEndpointBody) -> dict:
    """Live-test a self-hosted OpenAI-compatible endpoint WITHOUT storing it."""
    return await llm_provider.test_endpoint(body.base_url, body.model, body.api_key)
