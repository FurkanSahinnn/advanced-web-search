"""Retractions and corrections: reading the registers, and what a run does with them.

The payloads are canned: their shapes follow the documentation, not a live answer.
"""

from __future__ import annotations

import asyncio
import importlib
import json

import pytest

from advanced_web_search import export
from advanced_web_search.db import repositories
from advanced_web_search.retrieval.dedup import dedup_candidates
from advanced_web_search.sources import integrity
from advanced_web_search.sources.base import SourceCandidate
from tests.test_connector_mapping import answer  # noqa: F401  (fixture)
from tests.test_research_pipeline import node, of, run, start, world  # noqa: F401  (fixture)

PAPER, NOTICE = "10.1000/paper", "10.1000/notice"


def rec(status=None, url=None, checked=False):
    return {"status": status, "notice_url": url, "checked": checked}


# --------------------------------------------------------------------------- #
# Crossref: which end of the relation is the retracted article?
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("work, expected", [
    # The article: "updated-by" points to the notice.
    ({"DOI": PAPER, "updated-by": [{"DOI": NOTICE, "type": "retraction", "source": "retraction-watch"}]},
     rec("retracted", f"https://doi.org/{NOTICE}")),
    # The notice: "update-to" points to the article. The notice itself is fine.
    ({"DOI": NOTICE, "title": ["Retraction: A paper"],
      "update-to": [{"DOI": PAPER, "type": "retraction", "label": "Retraction"}]}, None),
    # The article was replaced by its notice under the same DOI.
    ({"DOI": PAPER, "update-to": [{"DOI": PAPER.upper(), "type": "withdrawal"}]},
     rec("retracted", f"https://doi.org/{PAPER}")),
    ({"DOI": PAPER, "updated-by": [{"DOI": NOTICE, "type": "correction"}]},
     rec("corrected", f"https://doi.org/{NOTICE}")),
    # The most serious of several notices counts.
    ({"DOI": PAPER, "updated-by": [{"DOI": "10.1000/e", "type": "erratum"},
                                   {"DOI": NOTICE, "type": "expression_of_concern"}]},
     rec("concern", f"https://doi.org/{NOTICE}")),
    ({"DOI": PAPER, "updated-by": [{"DOI": "10.1000/v2", "type": "new_version"}]}, None),
    ({"DOI": PAPER, "title": ["RETRACTED: A paper"]}, rec("retracted")),
    ({"DOI": PAPER, "title": ["Retracted articles and their citations"], "updated-by": None}, None),
    ({"DOI": PAPER, "updated-by": ["junk", {"type": "retraction"}]}, rec("retracted")),
])
def test_a_crossref_record(work, expected):
    assert integrity.from_crossref(work) == expected


@pytest.fixture
def registers(monkeypatch):
    """Canned Crossref and OpenAlex; ``None`` for a register that cannot be reached."""
    class Registers:
        works = [{"DOI": PAPER}, {"DOI": "10.1000/fine"}]
        notices = [{"DOI": NOTICE, "update-to": [{"DOI": PAPER, "type": "retraction"}]}]
        openalex = None

        def __init__(self):
            self.calls = []

        async def __call__(self, url, *, params, **kw):
            self.calls.append((url, params["filter"]))
            if "openalex" in url:
                return self.openalex and {"results": self.openalex}
            items = self.notices if params["filter"].startswith("updates:") else self.works
            return None if items is None else {"message": {"items": items}}

    r = Registers()
    monkeypatch.setattr(integrity, "fetch_json", r)
    monkeypatch.setattr(integrity, "_cache", {})
    return r


async def test_a_notice_is_found_even_if_the_article_does_not_mention_it(registers):
    found = await integrity.look_up([PAPER.upper(), "10.1000/fine", "10.1000/unknown"])
    assert found == {
        PAPER: rec("retracted", f"https://doi.org/{NOTICE}", True),
        "10.1000/fine": rec(checked=True),
        "10.1000/unknown": rec(),  # no register knows it, which is not the same as "fine"
    }
    assert registers.calls[0][1].count("doi:") == 3


async def test_an_unreachable_register_proves_nothing(registers):
    registers.works = registers.notices = None
    assert await integrity.look_up([PAPER]) == {PAPER: rec()}
    # Half an answer is none, unless it says something.
    registers.works = [{"DOI": PAPER}]
    assert await integrity.look_up([PAPER]) == {PAPER: rec()}
    # The second register steps in, and failures were not remembered.
    registers.openalex = [{"doi": f"https://doi.org/{PAPER}", "is_retracted": True}]
    assert await integrity.look_up([PAPER]) == {PAPER: rec("retracted", None, True)}


async def test_lookups_are_batched_and_remembered(registers):
    dois = [f"10.1000/{i}" for i in range(45)]
    registers.works = [{"DOI": d} for d in dois]
    assert all(r["checked"] for r in (await integrity.look_up(dois)).values())
    assert len(registers.calls) == 6
    await integrity.look_up(dois[:5])
    assert len(registers.calls) == 6
    # These would break the filter, or make a register refuse the whole batch.
    bad = ["10.1000/a,b", "not-a-doi"]
    assert await integrity.look_up(bad) == {d: rec() for d in bad}
    assert len(registers.calls) == 6


# --------------------------------------------------------------------------- #
# The other connectors
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("types, corrections, expected", [
    (["Journal Article", "Retracted Publication"], [("RetractionIn", "99")],
     rec("retracted", "https://pubmed.ncbi.nlm.nih.gov/99/")),
    (["Journal Article"], [("ErratumIn", "98"), ("ExpressionOfConcernIn", "97"), ("CommentIn", "1")],
     rec("concern", "https://pubmed.ncbi.nlm.nih.gov/97/")),
    (["Retraction of Publication"], [("RetractionOf", "11")], None),
    (["Published Erratum"], [("ErratumFor", "11")], None),
])
async def test_pubmed(answer, types, corrections, expected):  # noqa: F811
    xml = (
        "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>11</PMID><Article><PublicationTypeList>"
        + "".join(f"<PublicationType>{t}</PublicationType>" for t in types)
        + "</PublicationTypeList></Article><CommentsCorrectionsList>"
        + "".join(f'<CommentsCorrections RefType="{k}"><RefSource>J</RefSource><PMID>{i}</PMID>'
                  "</CommentsCorrections>" for k, i in corrections)
        + "</CommentsCorrectionsList></MedlineCitation></PubmedArticle></PubmedArticleSet>")
    summary = {"uid": "11", "title": "T", "pubtype": types}
    (c,) = await answer("academic_pubmed", {"esearchresult": {"idlist": ["11"]}},
                        {"result": {"11": summary}}, text=xml)
    assert c.integrity == expected


async def test_europepmc(answer):  # noqa: F811
    async def _one(**fields):
        payload = {"resultList": {"result": [{"id": "1", "source": "MED", "title": "T", **fields}]}}
        return (await answer("academic_europepmc", payload))[0].integrity

    def _notices(kind):
        return {"commentCorrection": [{"id": "9", "source": "MED", "type": kind}]}

    assert await _one(commentCorrectionList=_notices("Retraction in")) == rec(
        "retracted", "https://europepmc.org/abstract/MED/9")
    assert await _one(commentCorrectionList=_notices("Retraction of")) is None
    assert await _one(pubTypeList={"pubType": ["Retracted Publication"]}) == rec("retracted")
    assert await _one(pubTypeList={"pubType": "retraction of publication"}) is None


async def test_openalex(answer):  # noqa: F811
    async def _one(**fields):
        work = {"id": "https://openalex.org/W1", "display_name": "T", **fields}
        return (await answer("academic_openalex", {"results": [work]}))[0].integrity

    assert await _one(is_retracted=True) == rec("retracted", None, True)
    assert await _one(is_retracted=False) == rec(None, None, True)
    assert await _one() is None


def _hit(provider, found, **kw):
    return SourceCandidate(title="A paper", url="https://doi.org/x", provider=provider, kind="academic",
                           doi=PAPER, integrity=found, **kw).normalize()


def test_merging_keeps_the_bad_news(fresh_env):
    fine, bad = rec(checked=True), rec("retracted", "https://n.example")
    both = rec("retracted", "https://n.example", True)
    for pair in ((fine, bad), (bad, fine)):
        (c,) = dedup_candidates([_hit("a", pair[0]), _hit("b", pair[1], cited_by_count=1)])
        assert c.integrity == both
    pid = repositories.create_project("t", "q", "en")
    run_id = repositories.create_run(pid)["id"]
    cand = {"canonical_id": "doi:x", "title": "T", "integrity": bad}
    sid = repositories.upsert_source(run_id, cand)
    assert repositories.upsert_source(run_id, {**cand, "integrity": fine}) == sid
    repositories.upsert_source(run_id, {**cand, "integrity": None})
    assert json.loads(repositories.get_source(sid)["integrity"]) == both


# --------------------------------------------------------------------------- #
# In a run
# --------------------------------------------------------------------------- #

@pytest.fixture
def retracted(world, registers, monkeypatch):  # noqa: F811
    """The best hit of every search is a paper that was retracted."""
    search = world.search_all

    async def _search(query, **kw):
        paper = SourceCandidate(
            title="A paper on solar panels", url=f"https://doi.org/{PAPER}", provider="crossref",
            kind="academic", doi=PAPER, venue="Journal", cited_by_count=900,
            abstract=f"Solar panels never lose any output at all, as we found for {query}.",
        ).normalize()
        return [paper, *await search(query, **kw)]

    monkeypatch.setattr(node["researcher"].registry, "search_all", _search)
    return world


async def test_a_retracted_source_is_marked_demoted_and_warned_about(retracted):
    run_id = start("quick")
    events = await run(run_id)
    rows = repositories.get_sources(run_id)
    paper = next(s for s in rows if s["canonical_id"] == f"doi:{PAPER}")
    others = [s for s in rows if s["kept"] and s is not paper]
    assert paper["kept"] and paper["final_score"] < min(s["final_score"] for s in others)
    assert json.loads(paper["breakdown"])["integrity"] == "retracted"
    scored = [e["data"] for e in of(events, "source_scored") if e["data"]["source_id"] == paper["id"]]
    assert scored[-1]["integrity"] == rec("retracted", f"https://doi.org/{NOTICE}", True)
    assert scored[-1]["score"]["final_score"] == paper["final_score"]

    prompt = retracted.prompts("report")[0]
    refs = json.loads(repositories.get_report(run_id)["ref_ids"])
    n = refs.index(paper["id"]) + 1
    assert n == len(refs)
    assert f"[{n}] RETRACTED · A paper on solar panels" in prompt
    assert "Do not support any statement with them" in prompt


async def test_citing_it_leads_to_a_warning(retracted, monkeypatch):
    real = retracted.chat_json

    async def _cites_the_last(role, messages, **kw):
        out = await real(role, messages, **kw)
        text = messages[-1]["content"]
        if "extract the key factual claims" in text:
            out["claims"] = [{"text": "Claim 7 is alone.", "citations": [{"n": n}]} for n in (last,)]
        return out

    last = 0

    async def _stream(role, messages, **kw):
        nonlocal last
        import re

        last = int(re.search(r"\[(\d+)\] RETRACTED", messages[-1]["content"])[1])
        yield f"## Findings\n\nPanels last [1] and never age [{last}]."

    monkeypatch.setattr(node["synthesizer"], "chat_json", _cites_the_last)
    monkeypatch.setattr(node["synthesizer"], "chat_stream", _stream)
    run_id = start("quick")
    events = await run(run_id)
    (warning,) = of(events, "llm_warning")
    assert warning["data"]["kind"] == "retracted"
    assert f"[{last}] A paper on solar panels" in warning["message"]
    assert "1 claim(s) have no other source" in warning["message"]


async def test_without_a_register_nothing_is_claimed(retracted, registers):
    registers.works = registers.notices = None
    run_id = start("quick")
    events = await run(run_id)
    paper = next(s for s in repositories.get_sources(run_id) if s["canonical_id"] == f"doi:{PAPER}")
    assert {k: v for k, v in json.loads(paper["integrity"]).items() if k != "looked_up"} == rec()
    assert not of(events, "llm_warning") and "RETRACTED" not in retracted.prompts("report")[0]


async def test_a_register_that_hangs_does_not_hold_up_the_run(retracted, monkeypatch):
    async def _hang(*a, **kw):
        await asyncio.Event().wait()

    monkeypatch.setattr(integrity, "look_up", _hang)
    monkeypatch.setattr(importlib.import_module("advanced_web_search.graph.nodes.ranker"),
                        "_LOOKUP_TIMEOUT", 0.05)
    run_id = start("quick")
    await run(run_id)
    assert not any(json.loads(s["integrity"] or "{}").get("checked") for s in repositories.get_sources(run_id))


async def test_each_doi_is_looked_up_once_per_run(retracted, registers):
    await run(start("deep", gap_min_sources=999))
    asked = [f for url, f in registers.calls if "crossref" in url and f.startswith("doi:")]
    assert sum(PAPER in f for f in asked) == 1


def test_exports_and_the_api_say_so():
    from advanced_web_search.api.routes_projects import source_out

    src = {"id": 1, "title": "A paper", "canonical_id": f"doi:{PAPER}", "kind": "academic",
           "url": f"https://doi.org/{PAPER}",
           "integrity": json.dumps({**rec("retracted", f"https://doi.org/{NOTICE}", True), "looked_up": True})}
    for text in (export.to_bibtex([src]), export.to_ris([src]), export.to_csl_json([src]),
                 export.report_to_markdown(None, [src], {}), export.to_html(None, [src], {})):
        assert "RETRACTED" in text and NOTICE in text
    assert source_out(src).integrity.model_dump() == rec("retracted", f"https://doi.org/{NOTICE}", True)
    plain = {**src, "integrity": None}
    assert source_out(plain).integrity.model_dump() == rec()
    assert "RETRACTED" not in export.to_bibtex([plain])
