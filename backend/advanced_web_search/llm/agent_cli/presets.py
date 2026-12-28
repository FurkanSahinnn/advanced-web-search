"""Which model of a CLI each agent role gets, and what "a stronger model" means.

A run makes many small calls (planning, checking citations) and a few large ones, and
all of them count against the user's subscription. The presets differ in how much of
the strong model they use.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal, NamedTuple, Optional

from ..model_ids import CliModel, format_cli
from .base import Model

Tier = Literal["light", "mid", "strong"]
PRESETS = ("balanced", "best", "economical")

_PLAN: dict[str, dict[str, tuple[Tier, str]]] = {
    "balanced": {
        "planner": ("light", "medium"),
        "moderator": ("light", "medium"),
        "synthesizer": ("strong", "medium"),
        "verifier": ("mid", "medium"),
        "repo_planner": ("light", "medium"),
        "repo_explainer": ("mid", "low"),
    },
    "best": {
        "planner": ("mid", "medium"),
        "moderator": ("mid", "medium"),
        "synthesizer": ("strong", "high"),
        "verifier": ("strong", "medium"),
        "repo_planner": ("mid", "medium"),
        "repo_explainer": ("mid", "medium"),
    },
    "economical": {
        "planner": ("light", "low"),
        "moderator": ("light", "low"),
        "synthesizer": ("mid", "medium"),
        "verifier": ("light", "medium"),
        "repo_planner": ("light", "low"),
        "repo_explainer": ("light", "low"),
    },
}

_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

# These aliases exist in every version, so they also work before the first probe.
CLAUDE_FALLBACK = tuple(
    Model(name, label, ("low", "medium", "high"))
    for name, label in (("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku"))
)


class Tiers(NamedTuple):
    light: Model
    mid: Model
    strong: Model


def tiers(cli: str, models: Sequence[Model]) -> Optional[Tiers]:
    """The light, middle and strong model of a CLI, or None when that is not known."""
    if cli == "claude":
        by_id = {m.id: m for m in (*CLAUDE_FALLBACK, *models)}
        return Tiers(by_id["haiku"], by_id["sonnet"], by_id["opus"])
    if cli == "codex" and models:
        return _codex_tiers(models)
    return None  # OpenCode mixes providers; its list says nothing about strength


def _codex_tiers(models: Sequence[Model]) -> Tiers:
    """Codex has no fixed aliases, but it describes its models in a few words."""
    def pick(pattern: str, among: Sequence[Model]) -> Model | None:
        return next((m for m in among if re.search(pattern, f"{m.id} {m.description}", re.I)), None)

    current = [
        m for m in models
        if not re.search(r"legacy|previous generation|deprecated", m.description, re.I)
    ]
    strong = next((m for m in models if m.is_default), models[0])
    others = [m for m in current if m is not strong]
    light = (
        pick(r"affordable|cheap|\bmini\b|\bnano\b|simpler|easier", others)
        or pick(r"fast|efficient|small", others)
        or strong
    )
    mid = pick(
        r"everyday|balanced|go-to|efficient|fast", [m for m in others if m is not light]
    ) or strong
    return Tiers(light, mid, strong)


def _effort(model: Model, wanted: str) -> str | None:
    """The supported level closest to ``wanted``, preferring the lower one."""
    levels = [e for e in _EFFORTS if e in model.efforts]
    if not levels:
        return None
    rank = _EFFORTS.index(wanted)
    lower = [e for e in levels if _EFFORTS.index(e) <= rank]
    return lower[-1] if lower else levels[0]


def role_presets(cli: str, models: Sequence[Model]) -> dict[str, dict[str, str]]:
    """{preset: {role: model id}}."""
    found = tiers(cli, models)
    out: dict[str, dict[str, str]] = {}
    for name in PRESETS:
        out[name] = {}
        for role, (tier, effort) in _PLAN[name].items():
            if found is None:
                out[name][role] = format_cli(cli)
            else:
                model: Model = getattr(found, tier)
                out[name][role] = format_cli(cli, model.id, _effort(model, effort))
    return out


def stronger(current: CliModel, models: Sequence[Model]) -> CliModel | None:
    """The next stronger model of the same CLI, or None when there is none we know of."""
    found = tiers(current.cli, models)
    if found is None:
        return None
    ladder = [found.light, found.mid, found.strong]
    ids = [m.id for m in ladder]
    if current.cli == "claude":
        # Full names count too: claude-haiku-5-5 is on the "haiku" step.
        step = next((i for i, name in enumerate(ids) if name in current.model), None)
    else:
        step = ids.index(current.model) if current.model in ids else None
    if step is None:
        return None
    better = next((m for m in ladder[step + 1:] if m.id != ids[step]), None)
    if better is None:
        return None
    effort = _effort(better, current.effort) if current.effort in _EFFORTS else None
    return CliModel(current.cli, better.id, effort)
