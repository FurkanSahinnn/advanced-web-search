"""Loading of the embedding and reranker models, and life without them."""

from __future__ import annotations

import asyncio
import time

import pytest

from advanced_web_search.config import LOCAL_CONTEXT_TOKENS, LOCAL_TEXT_CHARS
from advanced_web_search.embeddings import embedder, loading, reranker
from advanced_web_search.graph.nodes import common
from advanced_web_search.llm import provider
from tests.test_research_pipeline import of, run, start, world  # noqa: F401

# conftest replaces these for every test; keep the real ones.
REAL = {
    m: {n: getattr(m, n) for n in ("load", "is_loaded")} | {"_load": m._load}
    for m in (embedder, reranker)
}
REAL_RERANK = reranker.rerank


class Offline(Exception):
    pass


def test_cached_model_needs_no_network(monkeypatch):
    monkeypatch.setattr(loading, "hub_reachable", lambda: pytest.fail("must not probe"))
    assert loading.load_first(["a"], lambda m, local: f"{m}-{local}") == ("a-True", "a")


def test_unreachable_hub_is_probed_once_and_never_downloaded_from(monkeypatch):
    probes, tries = [], []

    def _create(model, local):
        tries.append((model, local))
        raise Offline

    monkeypatch.setattr(loading, "hub_reachable", lambda: bool(probes.append(1)))
    assert loading.load_first(["a", "b"], _create) is None
    assert len(probes) == 1 and tries == [("a", True), ("b", True)]


def test_after_a_failed_download_only_cached_models_are_tried(monkeypatch):
    tries = []

    def _create(model, local):
        tries.append((model, local))
        if (model, local) != ("b", True):
            raise Offline
        return "B"

    monkeypatch.setattr(loading, "hub_reachable", lambda: True)
    assert loading.load_first(["a", "b"], _create) == ("B", "b")
    assert tries == [("a", True), ("a", False), ("b", True)]


def test_a_model_id_fastembed_does_not_know_falls_through_to_the_next(monkeypatch):
    def _create(model, local):
        if model == "typo":
            raise ValueError("unsupported model")
        if local:
            raise Offline
        return model

    monkeypatch.setattr(loading, "hub_reachable", lambda: True)
    assert loading.load_first(["typo", "ok"], _create) == ("ok", "ok")


def test_a_failed_load_is_not_repeated_for_a_while(monkeypatch, fresh_env):
    tries = []
    monkeypatch.setattr(embedder, "_model", None)
    monkeypatch.setattr(embedder, "_cooldown", loading.Cooldown())
    monkeypatch.setattr(embedder, "load_first", lambda *a: tries.append(1))
    load = REAL[embedder]["load"]
    assert not load() and not load() and len(tries) == 1
    monkeypatch.setattr(loading, "RETRY_AFTER", 0.0)
    assert not load() and len(tries) == 2


def test_lexical_ranking(monkeypatch):
    monkeypatch.setattr(reranker, "_load", lambda: (None, "lexical"))
    docs = ["Kedi maması", "Eğitim alanında yapay zekâ kullanımı", "Okul ve egitim", ""]
    scores = REAL_RERANK("yapay zeka eğitimde nasıl kullanılır", docs)
    assert scores[1] > scores[2] > scores[0] == scores[3] == 0
    assert REAL_RERANK("!?", docs) == [0.0] * 4 and REAL_RERANK("x", []) == []


@pytest.fixture
def no_models(monkeypatch):
    for m in (embedder, reranker):
        monkeypatch.setattr(m, "is_loaded", lambda: False)
        monkeypatch.setattr(m, "load", lambda: False)
    for name in ("embed_texts", "embed_query"):
        monkeypatch.setattr(embedder, name, lambda _: [])

    async def _none(_):
        return []

    monkeypatch.setattr(embedder, "aembed_texts", _none)
    monkeypatch.setattr(embedder, "aembed_query", _none)

    async def _lexical(query, docs):
        return reranker.lexical_scores(query, docs)

    monkeypatch.setattr(reranker, "arerank", _lexical)
    monkeypatch.setattr(reranker, "current_mode", lambda: "lexical")


async def test_a_run_without_models_warns_and_still_quotes_sources(world, no_models):  # noqa: F811
    began = time.monotonic()
    events = await run(start("standard"))
    assert time.monotonic() - began < 20
    assert sorted(w["data"]["kind"] for w in of(events, "llm_warning")) == ["embeddings", "reranker"]
    assert "Solar panels degrade by half a percent" in world.prompts("report")[0]
    assert any("degraded" in (e["message"] or "") for e in of(events, "log"))


async def test_loading_reports_progress(monkeypatch, fresh_env):
    frames = []

    def _emit(kind, run_id, *, node=None, message=None, **data):
        frames.append((kind, message, data))

    monkeypatch.setattr(common, "emit", _emit)
    monkeypatch.setattr(common, "_PROGRESS_EVERY", 0.02)
    monkeypatch.setattr(embedder, "is_loaded", lambda: False)
    monkeypatch.setattr(embedder, "load", lambda: time.sleep(0.15) or True)
    await common.ensure_models(1, "researcher", ["embed", "rerank"])
    assert frames and {f[0] for f in frames} == {"log"}
    assert frames[0][2]["phase"] == "model_load" and frames[0][2]["model"] == "embed"
    assert asyncio.all_tasks() == {asyncio.current_task()}


def test_ollama_is_asked_for_a_context_that_fits_the_evidence():
    """Its default would silently drop the start of the prompt."""
    params = provider._request_params("ollama_chat/qwen3:4b", temperature=0.2, max_tokens=None)
    assert params["num_ctx"] == LOCAL_CONTEXT_TOKENS > LOCAL_TEXT_CHARS / 3 + 5000
    assert "num_ctx" not in provider._request_params("openai/x", temperature=0.2, max_tokens=None)


def test_a_chosen_reranker_never_gives_way_to_the_non_commercial_one(monkeypatch):
    settings = reranker.get_settings()
    assert "jina" in reranker._candidate_models()[0]  # the default, unless one is chosen
    monkeypatch.setattr(settings, "rerank_model", "BAAI/bge-reranker-v2-m3")
    monkeypatch.setattr(reranker, "get_settings", lambda: settings)
    names = reranker._candidate_models()
    assert names[0] == "BAAI/bge-reranker-v2-m3" and len(names) > 1
    assert not [n for n in names if "jina" in n]
