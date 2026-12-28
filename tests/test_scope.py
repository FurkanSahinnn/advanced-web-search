"""The limits of a run on kinds, domains and dates."""

from __future__ import annotations

import json
import re

import pytest

from advanced_web_search.db import repositories
from advanced_web_search.sources import registry, snowball
from advanced_web_search.sources.base import SourceCandidate, SourceProvider
from advanced_web_search.sources.scope import Scope
from tests.test_connector_mapping import module
from tests.test_research_pipeline import node, of, run, start, world  # noqa: F401  (fixture)

# conftest.py replaces them with offline fakes.
_SEARCH_ALL, _EXPAND = registry.search_all, snowball.expand_citations


def web(url="https://a.example/x", **kw):
    return SourceCandidate(title="T", url=url, provider="brave", kind="web", **kw)


def paper(url="https://doi.org/10.1000/x", **kw):
    return SourceCandidate(title="T", url=url, provider="openalex", kind="academic", **kw)


def scope(**kw):
    return Scope.of(kw)


def test_nothing_set_limits_nothing():
    for config in (None, {}, {"kinds": [], "include_domains": [], "since": None}):
        assert not Scope.of(config) and Scope.of(config).problem(web()) is None
    assert Scope().web_queries("q") == ["q"]


@pytest.mark.parametrize("url, ok", [
    ("https://example.com/a", True), ("https://www.example.com:8443/a", True),
    ("https://news.EXAMPLE.com", True), ("https://notexample.com/", False),
    ("https://example.com.evil.net/", False), ("https://evil.net/?u=https://example.com", False),
    ("https://example.com@evil.net/", False), ("https://bücher.example/a", True), ("", False),
])
def test_domains_match_on_label_boundaries(url, ok):
    domains = ["example.com", "xn--bcher-kva.example"]
    assert (scope(include_domains=domains).problem(web(url)) is None) == ok
    assert (scope(exclude_domains=domains).problem(web(url)) is None) != ok


@pytest.mark.parametrize("cand, included", [
    (paper(), False),  # nobody knows where it was published
    (paper(raw={"primary_location": {"landing_page_url": "https://www.nature.com/articles/1"}}), True),
    (paper(raw={"link": [{"URL": "https://media.nature.com/1.pdf"}]}), True),
    (paper(pdf_url="https://nature.com/1.pdf"), True),
    (paper("https://nature.com/articles/1"), True),
    (paper(raw={"reference": [{"URL": "https://nature.com/2"}], "title": "https://nature.com"}), False),
])
def test_a_work_is_judged_by_all_its_known_addresses(cand, included):
    assert (scope(include_domains=["nature.com"]).problem(cand) is None) == included
    # Excluding takes the publisher's own page, or no other known copy.
    assert (scope(exclude_domains=["nature.com"]).problem(cand) is None) != included


def test_another_copy_saves_an_excluded_work():
    limits = scope(exclude_domains=["nature.com"])
    cand = paper(pdf_url="https://nature.com/1.pdf", raw={"pdf_url": "https://repo.example/1.pdf"})
    assert limits.problem(cand) is None
    limits.clean(cand)
    assert cand.pdf_url is None
    assert scope(include_domains=["doi.org"]).problem(cand) is None


@pytest.mark.parametrize("day, ok", [
    ("2023-05-31", False), ("2023-06-01", True), ("2024-02-29", True), ("2024-03-01", False),
    ("2023-05", False), ("2023-06", True), ("2023", True), ("2022", False), ("2024", True), ("2025", False),
    ("2024-02-29T23:00:00Z", True), (None, True), ("Spring 2020", True),
])
def test_the_period(day, ok):
    limits = scope(since="2023-06-01", until="2024-02-29")
    assert (limits.problem(web(published_date=day)) is None) == ok


def test_kinds():
    limits = scope(kinds=["academic"])
    assert limits.problem(web()) == "kind" and limits.problem(paper()) is None
    assert scope(kinds=["web"]).problem(SourceCandidate("T", "https://a.example", "arxiv", "preprint")) == "kind"


def test_site_operators():
    assert scope(include_domains=["a.com"], exclude_domains=["x.a.com"]).web_queries("q") == [
        "q site:a.com -site:x.a.com"]
    assert scope(include_domains=["a.com", "b.com"]).web_queries("q") == ["q (site:a.com OR site:b.com)"]
    many = [f"d{i}.com" for i in range(50)]
    queries = scope(include_domains=many).web_queries("q")
    assert len(queries) == 3 and all(f"site:{d}" in " ".join(queries) for d in many)


async def test_the_registry_enforces_what_providers_ignore(monkeypatch):
    asked = []

    class _Web(SourceProvider):
        name, kind = "w", "web"

        async def search(self, query, *, limit=8, scope=None, language=None):
            asked.append((self.name, query))
            return [web("https://a.com/1"), web("https://b.com/1"),
                    web("https://a.com/2", published_date="2001-01-01")]

    class _Native(_Web):
        name, filters_domains = "native", True

    class _Papers(_Web):
        name, kind = "p", "academic"

    monkeypatch.setattr(registry, "all_providers", lambda: [_Web(), _Native(), _Papers()])
    hits = await _SEARCH_ALL("q", scope=scope(kinds=["web"], include_domains=["a.com"], since="2020-01-01"))
    assert asked == [("w", "q site:a.com"), ("native", "q")]
    assert {c.url for c in hits} == {"https://a.com/1"}


@pytest.mark.parametrize("name, key, expected", [
    ("academic_openalex", "filter", "from_publication_date:2023-01-01,to_publication_date:2024-01-31"),
    ("academic_crossref", "filter", "from-pub-date:2023-01-01,until-pub-date:2024-01-31"),
    ("academic_europepmc", "query", "(q) AND (FIRST_PDATE:[2023-01-01 TO 2024-01-31])"),
    ("academic_semanticscholar", "publicationDateOrYear", "2023-01-01:2024-01-31"),
    ("academic_pubmed", "mindate", "2023/01/01"),
    ("web_brave", "freshness", "2023-01-01to2024-01-31"),
])
async def test_providers_that_filter_by_date(monkeypatch, fresh_env, name, key, expected):
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    mod, seen = module(name), []

    async def _json(url, **kw):
        seen.append(kw["params"])

    monkeypatch.setattr(mod, "fetch_json", _json)
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, SourceProvider)
               and c is not SourceProvider)
    await cls().search("q", scope=scope(since="2023-01-01", until="2024-01-31"))
    assert seen[0][key] == expected
    await cls().search("q", scope=scope())
    assert not str(seen[1].get(key) or "").count("2023")


async def test_snowballing_respects_the_scope(monkeypatch):
    filters = []

    async def _json(url, params=None, **kw):
        filters.append(params["filter"])
        return {"results": [{"id": f"https://openalex.org/W{i}", "display_name": f"T{i}",
                             "publication_date": f"{2018 + i}-05-05"} for i in range(6)]}

    monkeypatch.setattr(snowball, "fetch_json", _json)
    seed = {"provider": "openalex", "raw": json.dumps(
        {"id": "https://openalex.org/W9", "display_name": "S", "referenced_works": ["W1"]})}
    found = await _EXPAND([seed], scope=scope(since="2022-01-01"))
    assert {c.published_date[:4] for c in found} == {"2022", "2023"}
    assert filters == ["openalex_id:W1", "cites:W9,from_publication_date:2022-01-01"]


# --------------------------------------------------------------------------- #
# In a run
# --------------------------------------------------------------------------- #

def limited(depth="quick", **limits):
    run_id = start(depth)
    row = repositories.get_run(run_id)
    config = {**json.loads(row["config"] or "{}"), "scope": limits}
    return repositories.create_run(row["project_id"], config=config)["id"]


@pytest.fixture
def searches(world, monkeypatch):  # noqa: F811
    seen, real = [], world.search_all

    async def _search(query, *, scope, **kw):
        seen.append(scope)
        return [c for c in await real(query) if not scope.problem(c)]

    monkeypatch.setattr(node["researcher"].registry, "search_all", _search)
    return seen


async def test_undated_sources_rank_lower_when_a_period_is_set(world, searches):  # noqa: F811
    def _handbook(run_id):
        return next(s for s in repositories.get_sources(run_id) if s["title"] == "Panel handbook")

    free, dated = limited(), limited(since="2024-01-01")
    await run(free)
    events = await run(dated)
    assert searches[-1].since == "2024-01-01" and not searches[0]
    before, after = _handbook(free), _handbook(dated)
    assert after["final_score"] == pytest.approx(before["final_score"] * 0.8, abs=1e-3)
    assert json.loads(after["breakdown"])["date"] == "unknown"
    assert not of(events, "llm_warning")


async def test_too_narrow_limits_are_reported(world, searches):  # noqa: F811
    run_id = limited(include_domains=["site1.example"])
    events = await run(run_id)
    assert all(s["url"].startswith("https://site1.example/") for s in repositories.get_sources(run_id))
    (warning,) = of(events, "llm_warning")
    assert warning["data"]["kind"] == "scope" and re.search(r"only [12] source", warning["message"])


async def test_no_snowballing_without_academic_sources(world, searches, monkeypatch):  # noqa: F811
    async def _papers(query, *, scope, **kw):
        return [SourceCandidate(
            title=f"Paper {i}", url=f"https://doi.org/10.1000/{i}", provider="openalex", kind="academic",
            doi=f"10.1000/{i}", abstract="Solar panels age.", venue="Journal", cited_by_count=900,
            published_date="2025-01-01").normalize() for i in range(3)]

    expanded = []

    async def _expand(seeds, **kw):
        expanded.append(kw["scope"])
        return []

    monkeypatch.setattr(node["researcher"].registry, "search_all", _papers)
    monkeypatch.setattr(snowball, "expand_citations", _expand)
    await run(limited("deep", kinds=["web"]))
    assert not expanded
    await run(limited("deep", kinds=["academic"]))
    assert [s.kinds for s in expanded] == [("academic",)]
