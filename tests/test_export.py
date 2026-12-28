"""Every export format, with the characters that break naive escaping."""

from __future__ import annotations

import json
from html.parser import HTMLParser

import pytest

from advanced_web_search import export

URL = "https://x.example/a_(b)?q=1&r=2"
SOURCE = {
    "id": 1, "title": "R&D *costs* 50% of [GDP] <i>_now_</i>", "authors": ["Doe, Jane"],
    "published_date": "2024-05-01", "venue": "Acme & Sons", "url": URL, "kind": "web",
    "canonical_id": f"url:{URL}",
}
PAPER = {
    "id": 2, "title": "Back\\slash {braces}", "authors": ["Ada Lovelace"], "kind": "academic",
    "published_date": "2020", "venue": "Nature", "url": "https://doi.org/10.1234/a_b&c",
    "canonical_id": "doi:10.1234/a_b&c",
}
REPORT = {
    "markdown": f"See [the *site*]({URL}) and **bold** & <script>alert(1)</script> [1].\n\n"
                '[quoted](https://y.example/?a="b"&c=*d*)',
    "language": "en", "ref_ids": "[1, 2]",
}
PROJECT = {"title": "A *title* & more", "root_query": "Why?"}


class Page(HTMLParser):
    """What a browser would see."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.tags: set[str] = set()
        self.text = ""
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        if tag == "a":
            self.hrefs.append(dict(attrs)["href"])

    def handle_data(self, data):
        self.text += data


def test_html_links_open_the_original_url():
    html = export.to_html(REPORT, [SOURCE, PAPER], PROJECT)
    assert "&amp;amp;" not in html
    page = Page(html)
    assert page.hrefs.count(URL) == 2  # in the text and in the bibliography
    assert 'https://y.example/?a="b"&c=*d*' in page.hrefs
    assert "https://doi.org/10.1234/a_b&c" in page.hrefs
    assert SOURCE["title"] in page.text  # shown as written, not as markup
    assert "alert(1)" in page.text and "<script>alert(1)" not in html


def test_markdown():
    text = export.report_to_markdown(REPORT, [SOURCE, PAPER], PROJECT)
    assert REPORT["markdown"] in text  # the report itself is already markdown
    assert f"<{URL}>" in text and "<https://doi.org/10.1234/a_b&c>" in text
    assert r"R&D \*costs\* 50% of \[GDP\] \<i\>\_now\_\</i\>" in text
    assert text.startswith(r"# A \*title\* & more")


def test_bibtex():
    text = export.to_bibtex([SOURCE, PAPER])
    assert f"url = {{{URL}}}" in text  # verbatim field: \& would end up in the link
    assert "doi = {10.1234/a_b&c}" in text
    assert r"R\&D *costs* 50\% of" in text
    assert r"Back\textbackslash{}slash \{braces\}" in text
    assert text.count("{") - text.count(r"\{") == text.count("}") - text.count(r"\}")


def test_bibtex_url_cannot_close_the_field():
    text = export.to_bibtex([{**SOURCE, "url": "https://x.example/}, note={x\\y"}])
    assert "https://x.example/%7D,%20note=%7Bx%5Cy" in text


def test_ris():
    text = export.to_ris([SOURCE, PAPER])
    lines = text.splitlines()
    assert f"UR  - {URL}" in lines and "DO  - 10.1234/a_b&c" in lines
    assert f"TI  - {SOURCE['title']}" in lines
    assert lines.count("ER  - ") == 2 or sum(line.startswith("ER  -") for line in lines) == 2


def test_csl_json():
    first, second = json.loads(export.to_csl_json([SOURCE, PAPER]))
    assert (first["title"], first["URL"]) == (SOURCE["title"], URL)
    assert second["DOI"] == "10.1234/a_b&c"


def test_csl_ids_are_unique():
    # A reference manager keeps only one of several entries with the same id.
    pages = [{"id": i, "title": f"Page {i}", "provider": "tavily", "published_date": "2025"} for i in range(30)]
    assert len({item["id"] for item in json.loads(export.to_csl_json(pages))}) == 30


@pytest.mark.parametrize("fmt", ["bibtex", "ris", "csl"])
def test_single_citation(fmt):
    assert "10.1234/a_b&c" in export.single_citation(PAPER, fmt)


def test_a_web_page_with_a_site_name_is_not_an_article():
    page = {**SOURCE, "venue": "Blog", "provider": "duckduckgo"}
    bibtex = export.to_bibtex([page])
    assert bibtex.startswith("@misc{") and "howpublished = {Blog}" in bibtex
    assert "journal" not in bibtex and f"url = {{{URL}}}" in bibtex
    assert export.to_ris([page]).startswith("TY  - ELEC")
    assert json.loads(export.to_csl_json([page]))[0]["type"] == "webpage"
    assert export.to_bibtex([PAPER]).startswith("@article{")


def test_sources_that_were_not_cited_are_marked_and_keep_their_number():
    third = {**PAPER, "id": 3, "title": "Third"}
    report = {"markdown": "Yes [1, 3]. [2](https://x.example)", "language": "en", "ref_ids": "[1, 2, 3]"}
    sources = [SOURCE, PAPER, third]
    listed = export.report_to_markdown(report, sources, PROJECT).split("References")[1].split("\n")
    marked = [line[:2] for line in listed if "not cited" in line]
    assert marked == ["2."] and [line[:2] for line in listed if line[:1].isdigit()] == ["1.", "2.", "3."]
    page = export.to_html(report, sources, PROJECT)
    assert page.count("not cited") == 1 and '<li value="3">' in page
    # Without the mapping nobody knows which source a number meant.
    assert "not cited" not in export.report_to_markdown({**report, "ref_ids": None}, sources, PROJECT)
    # The writer had nothing to cite: other sources of the run are not references.
    assert "Third" not in export.report_to_markdown({**report, "ref_ids": "[]"}, sources, PROJECT)
