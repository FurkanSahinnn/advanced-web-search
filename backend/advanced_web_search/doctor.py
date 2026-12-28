"""`advanced-web-search doctor`: is everything there that the app needs?

Prints what it finds and nothing secret: keys are reported as present or absent. It
asks no model anything, so it costs nothing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

from . import __version__, paths
from .config import get_settings

_STATES = {
    "ready": "ready",
    "signed_out": "installed, not signed in",
    "limit_reached": "usage limit reached",
    "not_installed": "not installed",
    "unreachable": "not reachable from this container",
    "error": "found, but not working",
}


async def collect() -> dict[str, Any]:
    from .db import database
    from .llm import agent_cli, provider, vault

    try:
        clis, models, status = await asyncio.gather(
            agent_cli.status.get_all(refresh=True), provider.ollama_models(), provider.llm_status()
        )
    finally:
        await agent_cli.shutdown()
    settings = get_settings()
    custom = vault.current_custom_endpoint()
    cloud = vault.available_cloud_providers()
    chosen = vault.current_active_llm()["kind"]
    has_custom = bool(custom["base_url"] and custom["model"])
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "data_dir": str(settings.data_path),
        "data_dir_source": paths.describe_data_dir(settings.data_path),
        "web_ui_built": (Path(__file__).parent / "web" / "index.html").is_file(),
        "vector_search": database.vec_available(),
        "clis": clis,
        "ollama": {"url": vault.current_ollama_base_url(), "models": models},
        "keys": {
            # Stored ones need the master password, which only the running app has.
            "available": cloud,
            "locked": [p for p in vault.cloud_providers_with_keys() if vault.key_is_locked(p)],
        },
        "custom_endpoint": has_custom,
        # Without a choice of the user, `default_model` names a guess even if nothing runs it.
        "selected_model": None if status.mode == "none" and chosen == "auto" else status.default_model,
        "selected_model_usable": status.mode != "none" and status.note is None,
        "ok": bool(cloud or models or has_custom or any(c["state"] == "ready" for c in clis)),
    }


def _print(report: dict[str, Any]) -> None:
    print(f"Advanced Web Search {report['version']} (Python {report['python']})")
    print(f"  Data folder:  {report['data_dir']} ({report['data_dir_source']})")
    print(f"  Web page:     {'built' if report['web_ui_built'] else 'NOT built'}")
    if not report["vector_search"]:
        print("  Search:       by words only, not by meaning: this Python's SQLite cannot load")
        print("                extensions. Install uv and run ./setup.sh --method uv")
    print("\nPrograms on this computer (no API key needed)")
    for cli in report["clis"]:
        version = f" {cli['version']}" if cli["version"] else ""
        print(f"  {cli['label']}{version}: {_STATES.get(cli['state'], cli['state'])}")
        if cli["path"]:
            print(f"      Path:     {cli['path']}")
        account = ", ".join(v for v in (cli["account"], cli["plan"]) if v)
        if account:
            print(f"      Account:  {account}")
        for limit in cli["limits"]:
            reset = f", resets {limit['resets_at']}" if limit["resets_at"] else ""
            print(f"      {limit['label'] + ':':<9} {limit['used_percent']:g}% used{reset}")
        if cli["state"] == "signed_out":
            print(f"      Sign in:  {cli['login_command']}")
        elif cli["state"] == "not_installed":
            print(f"      Install:  {cli['install_command']}")
        if cli["error"] and cli["state"] != "not_installed":
            print(f"      {cli['error']}")
    print("\nOther models")
    models = report["ollama"]["models"]
    print(f"  Ollama:       {', '.join(models) if models else 'not running, or no model'}")
    print(f"  API keys:     {', '.join(report['keys']['available']) or 'none'}")
    if report["keys"]["locked"]:
        print(f"  Locked keys:  {', '.join(report['keys']['locked'])} (unlock them in Settings)")
    print(f"  Own endpoint: {'configured' if report['custom_endpoint'] else 'none'}")
    if report["selected_model"]:
        unusable = "" if report["selected_model_usable"] else " (cannot be used right now)"
        print(f"\nSelected model: {report['selected_model']}{unusable}")
    else:
        print("\nSelected model: none yet, choose one on the app's Home page")
    if report["ok"]:
        print("OK: at least one language model can be used.")
    else:
        print("No usable language model. Install or sign in to one of the programs above,")
        print("start Ollama, or add an API key in Settings.")


def run(as_json: bool) -> int:
    from .db import database

    logging.basicConfig(level=logging.ERROR)
    try:
        database.init_db()
        report = asyncio.run(collect())
    except OSError as exc:
        print(f"ERROR: cannot use the data directory: {exc}", file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        _print(report)
    return 0 if report["ok"] else 1
