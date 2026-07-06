"""Offline unit tests for the GitHub client.

Mocks ONLY the shared HTTP boundary (``fetch_json_meta`` / ``fetch_text``) and
exercises the real parsing, token-header, rate-limit, and normalization logic.
Never touches the network. Matches the suite's "mock the external seam" style.
"""

from __future__ import annotations

import base64


from advanced_web_search.github import client


def _search_payload():
    return {
        "total_count": 2,
        "items": [
            {
                "full_name": "mlflow/mlflow",
                "html_url": "https://github.com/mlflow/mlflow",
                "description": "Open source platform for the ML lifecycle",
                "stargazers_count": 18000,
                "forks_count": 4000,
                "open_issues_count": 1200,
                "language": "Python",
                "topics": ["mlops", "experiment-tracking"],
                "license": {"spdx_id": "Apache-2.0"},
                "pushed_at": "2026-06-01T00:00:00Z",
                "created_at": "2018-06-05T00:00:00Z",
                "default_branch": "master",
                "owner": {"login": "mlflow"},
                "fork": False,
                "archived": False,
            },
            {
                "full_name": "someone/awesome-fork",
                "html_url": "https://github.com/someone/awesome-fork",
                "stargazers_count": 5,
                "owner": {"login": "someone"},
                "fork": True,  # low quality → dropped by is_low_quality_repo
            },
        ],
    }


async def test_search_repos_parses_items_and_rate(monkeypatch):
    async def fake_meta(url, **kw):
        return _search_payload(), 200, {
            "x-ratelimit-remaining": "27",
            "x-ratelimit-limit": "30",
            "x-ratelimit-reset": "1750000000",
        }

    monkeypatch.setattr(client, "fetch_json_meta", fake_meta)
    res = await client.search_repos("mlops tracking", per_page=10)

    assert res.total_count == 2
    assert len(res.items) == 2
    assert res.rate.remaining == 27
    assert res.rate.limit == 30
    assert res.rate.exhausted is False
    assert res.status == 200


async def test_search_repos_rate_limit_403_never_raises(monkeypatch):
    async def fake_meta(url, **kw):
        # 403 with remaining=0 → hard rate-limit exhaustion.
        return None, 403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1750000000"}

    monkeypatch.setattr(client, "fetch_json_meta", fake_meta)
    res = await client.search_repos("anything")

    assert res.items == []            # degraded, never raised
    assert res.status == 403
    assert res.rate.exhausted is True
    assert res.rate.remaining == 0


async def test_search_repos_empty_query_short_circuits(monkeypatch):
    called = False

    async def fake_meta(url, **kw):
        nonlocal called
        called = True
        return None, 0, {}

    monkeypatch.setattr(client, "fetch_json_meta", fake_meta)
    res = await client.search_repos("   ")
    assert res.items == []
    assert called is False  # no network for an empty query


def test_token_header_presence(monkeypatch):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret123")
    # Vault import inside _token() may fail offline; that's fine — env wins.
    h = client._headers()
    assert h["Authorization"] == "Bearer ghp_secret123"
    assert h["Accept"] == "application/vnd.github+json"

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    h2 = client._headers()
    assert "Authorization" not in h2  # keyless still produces valid headers


async def test_fetch_readme_base64_decode(monkeypatch):
    body = "# mlflow\n\nAn open source ML lifecycle platform."
    encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")

    async def fake_meta(url, **kw):
        return {"content": encoded, "encoding": "base64"}, 200, {}

    monkeypatch.setattr(client, "fetch_json_meta", fake_meta)
    text = await client.fetch_readme("mlflow", "mlflow")
    assert text == body


async def test_fetch_readme_missing_returns_none(monkeypatch):
    async def fake_meta(url, **kw):
        return None, 404, {}

    monkeypatch.setattr(client, "fetch_json_meta", fake_meta)
    assert await client.fetch_readme("no", "such") is None


def test_normalize_and_low_quality():
    items = _search_payload()["items"]
    good = client.normalize_repo(items[0])
    assert good["full_name"] == "mlflow/mlflow"
    assert good["stars"] == 18000
    assert good["license"] == "Apache-2.0"
    assert good["topics"] == ["mlops", "experiment-tracking"]
    assert good["language"] == "Python"

    assert client.is_low_quality_repo(items[0]) is False
    assert client.is_low_quality_repo(items[1]) is True  # a fork
    assert client.is_low_quality_repo({"archived": True}) is True
    assert client.is_low_quality_repo({"mirror_url": "x"}) is True


def test_normalize_malformed_payload_degrades():
    # A garbage payload must not raise; it yields neutral defaults.
    out = client.normalize_repo({"stargazers_count": "not-an-int", "topics": "nope"})
    assert out["stars"] == 0
    assert out["topics"] == []
    assert out["full_name"] == ""
