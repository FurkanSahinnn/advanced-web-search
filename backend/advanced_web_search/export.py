"""
Citation & report export.

Pure string templating — no third-party dependencies. Every function is
defensive: missing/None fields collapse to sensible blanks and never raise.

A "source" here is a DB row dict as returned by `repositories.get_sources` /
`get_source` (authors is a JSON-encoded string; published_date is 'YYYY' or
'YYYY-MM-DD'). DOI is best-effort extracted from canonical_id / url.

Public surface:
  to_bibtex, to_ris, to_csl_json, report_to_markdown, to_html, single_citation
"""

from __future__ import annotations

import html as _html
import json
import re
from typing import Any, Optional

# --------------------------------------------------------------------------- #
# Field extraction helpers
# --------------------------------------------------------------------------- #

def _s(value: Any) -> str:
    """Coerce any value to a stripped string (None -> '')."""
    if value is None:
        return ""
    return str(value).strip()


def _authors(src: dict) -> list[str]:
    """Parse the `authors` field into a list of name strings.

    Handles a JSON-encoded string, an already-decoded list, or None. Each entry
    may be a plain string or a dict (we look at common name keys).
    """
    raw = (src or {}).get("authors")
    parsed: Any = raw
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except Exception:
            # Treat a non-JSON string as a single author name.
            return [raw]
    if parsed is None:
        return []
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, (list, tuple)):
        return [_s(parsed)] if _s(parsed) else []

    out: list[str] = []
    for a in parsed:
        if a is None:
            continue
        if isinstance(a, str):
            name = a.strip()
        elif isinstance(a, dict):
            name = (
                _s(a.get("name"))
                or _s(a.get("display_name"))
                or " ".join(p for p in (_s(a.get("given")), _s(a.get("family"))) if p)
                or _s(a.get("raw"))
            )
        else:
            name = _s(a)
        if name:
            out.append(name)
    return out


def _year(src: dict) -> str:
    """First 4 chars of published_date if they look like a year, else ''."""
    d = _s((src or {}).get("published_date"))
    if len(d) >= 4 and d[:4].isdigit():
        return d[:4]
    return ""


def _doi(src: dict) -> str:
    """Best-effort DOI extraction from doi/canonical_id/url fields (no leading 'doi:')."""
    src = src or {}
    candidates = [
        _s(src.get("doi")),
        _s(src.get("canonical_id")),
        _s(src.get("url")),
        _s(src.get("pdf_url")),
    ]
    for c in candidates:
        if not c:
            continue
        m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", c, re.IGNORECASE)
        if m:
            return m.group(0).rstrip(".,;)")
    return ""


def _name_parts(name: str) -> tuple[str, str]:
    """Split a display name into (family, given). Best-effort, never raises."""
    name = _s(name)
    if not name:
        return ("", "")
    if "," in name:
        family, _, given = name.partition(",")
        return (family.strip(), given.strip())
    bits = name.split()
    if len(bits) == 1:
        return (bits[0], "")
    return (bits[-1], " ".join(bits[:-1]))


def _last_name(name: str) -> str:
    return _name_parts(name)[0]


def _cite_key(src: dict, i: int) -> str:
    """A reasonably unique, human-friendly BibTeX/RIS key.

    Shape: <FirstAuthorLastname><Year><providerish>. Falls back to
    'aws<id>' or 'aws<i>' when nothing usable exists.
    """
    src = src or {}
    authors = _authors(src)
    last = _last_name(authors[0]) if authors else ""
    last = re.sub(r"[^A-Za-z0-9]", "", last)
    year = _year(src)
    prov = re.sub(r"[^A-Za-z0-9]", "", _s(src.get("provider")))[:8]
    parts = [p for p in (last, year, prov) if p]
    key = "".join(parts)
    if not key:
        sid = _s(src.get("id"))
        key = f"aws{sid}" if sid else f"aws{i}"
    return key


def _unique_key(src: dict, i: int, used_keys: set[str]) -> str:
    """``_cite_key``, told apart from the ones already used in the same list."""
    key = base = _cite_key(src, i)
    n = 1
    while key in used_keys:
        n += 1
        key = f"{base}{chr(ord('a') + n - 2)}" if n - 2 < 26 else f"{base}{n}"
    used_keys.add(key)
    return key


def _is_article(src: dict) -> bool:
    """Heuristic: academic/preprint sources with a venue are @article/JOUR."""
    src = src or {}
    kind = _s(src.get("kind")).lower()
    if kind in ("academic", "preprint", "journal", "paper", "article"):
        return True
    # The "venue" of a web page is the name of its site, not a journal.
    return kind not in ("web", "code") and bool(_s(src.get("venue")))


# --------------------------------------------------------------------------- #
# BibTeX
# --------------------------------------------------------------------------- #

_BIB_SPECIAL = str.maketrans({
    "\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    **{ch: "\\" + ch for ch in "&%$#_{}"},
})


def _bib_escape(text: Any) -> str:
    """Escape characters that break BibTeX field values."""
    return re.sub(r"\s+", " ", _s(text)).translate(_BIB_SPECIAL)


def _bib_verbatim(text: Any) -> str:
    """A url/doi value. These fields are read verbatim: an escaped ``\\&`` or
    ``\\_`` would end up in the link, only braces and backslashes must go."""
    out = re.sub(r"\s+", "%20", _s(text))
    return out.replace("\\", "%5C").replace("{", "%7B").replace("}", "%7D")


def _bibtex_entry(src: dict, i: int, used_keys: set[str]) -> str:
    src = src or {}
    is_art = _is_article(src)
    etype = "article" if is_art else "misc"

    key = _unique_key(src, i, used_keys)

    fields: list[tuple[str, str]] = []
    title = _bib_escape(src.get("title")) or _bib_escape(src.get("canonical_id"))
    if title:
        fields.append(("title", title))
    authors = _authors(src)
    if authors:
        fields.append(("author", " and ".join(_bib_escape(a) for a in authors)))
    year = _year(src)
    if year:
        fields.append(("year", year))
    venue = _bib_escape(src.get("venue"))
    if venue:
        fields.append(("journal" if is_art else "howpublished", venue))
    doi = _doi(src)
    if doi:
        fields.append(("doi", _bib_verbatim(doi)))
    url = _s(src.get("url")) or _s(src.get("pdf_url"))
    if url:
        fields.append(("url", _bib_verbatim(url)))
    note_bits = [b for b in (_integrity_note(src), _s(src.get("provider")), _s(src.get("kind"))) if b]
    if note_bits:
        fields.append(("note", _bib_escape(" / ".join(note_bits))))

    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields)
    return f"@{etype}{{{key},\n{body}\n}}"


def to_bibtex(sources: list[dict]) -> str:
    """Render sources as a BibTeX bibliography string."""
    sources = sources or []
    used: set[str] = set()
    entries = [_bibtex_entry(s, i + 1, used) for i, s in enumerate(sources)]
    return "\n\n".join(entries) + ("\n" if entries else "")


# --------------------------------------------------------------------------- #
# RIS
# --------------------------------------------------------------------------- #

def _ris_clean(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", _s(text)).strip()


def _ris_record(src: dict) -> str:
    src = src or {}
    is_art = _is_article(src)
    lines: list[str] = []
    lines.append(f"TY  - {'JOUR' if is_art else 'ELEC'}")

    title = _ris_clean(src.get("title")) or _ris_clean(src.get("canonical_id"))
    if title:
        lines.append(f"TI  - {title}")
    for a in _authors(src):
        family, given = _name_parts(a)
        au = f"{family}, {given}".strip().rstrip(",") if family else _ris_clean(a)
        if au:
            lines.append(f"AU  - {au}")
    year = _year(src)
    if year:
        lines.append(f"PY  - {year}")
    venue = _ris_clean(src.get("venue"))
    if venue:
        lines.append(f"{'JO' if is_art else 'T2'}  - {venue}")
    doi = _doi(src)
    if doi:
        lines.append(f"DO  - {doi}")
    url = _s(src.get("url")) or _s(src.get("pdf_url"))
    if url:
        lines.append(f"UR  - {_ris_clean(url)}")
    abstract = _ris_clean(src.get("abstract"))
    if abstract:
        lines.append(f"AB  - {abstract}")
    if note := _integrity_note(src):
        lines.append(f"N1  - {_ris_clean(note)}")
    lines.append("ER  - ")
    return "\n".join(lines)


def to_ris(sources: list[dict]) -> str:
    """Render sources as RIS records."""
    sources = sources or []
    records = [_ris_record(s) for s in sources]
    return "\n\n".join(records) + ("\n" if records else "")


# --------------------------------------------------------------------------- #
# CSL-JSON
# --------------------------------------------------------------------------- #

def _csl_item(src: dict, i: int, used_keys: set[str]) -> dict:
    src = src or {}
    item: dict[str, Any] = {
        "id": _unique_key(src, i, used_keys),
        "type": "article-journal" if _is_article(src) else "webpage",
    }
    title = _s(src.get("title")) or _s(src.get("canonical_id"))
    if title:
        item["title"] = title

    authors = []
    for a in _authors(src):
        family, given = _name_parts(a)
        if family or given:
            entry: dict[str, str] = {}
            if family:
                entry["family"] = family
            if given:
                entry["given"] = given
            authors.append(entry)
    if authors:
        item["author"] = authors

    year = _year(src)
    if year:
        try:
            item["issued"] = {"date-parts": [[int(year)]]}
        except Exception:
            pass

    venue = _s(src.get("venue"))
    if venue:
        item["container-title"] = venue
    doi = _doi(src)
    if doi:
        item["DOI"] = doi
    url = _s(src.get("url")) or _s(src.get("pdf_url"))
    if url:
        item["URL"] = url
    abstract = _s(src.get("abstract"))
    if abstract:
        item["abstract"] = abstract
    if note := _integrity_note(src):
        item["note"] = note
    return item


def to_csl_json(sources: list[dict]) -> str:
    """Render sources as a CSL-JSON array string."""
    sources = sources or []
    used: set[str] = set()
    items = [_csl_item(s, i + 1, used) for i, s in enumerate(sources)]
    return json.dumps(items, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Human-readable reference line
# --------------------------------------------------------------------------- #

def _reference_parts(src: dict) -> tuple[str, str]:
    """(citation text, link) for one source: Authors (Year). Title. Venue. + DOI/URL."""
    src = src or {}
    parts: list[str] = []
    authors = _authors(src)
    if authors:
        if len(authors) > 6:
            authors = authors[:6] + ["et al."]
        parts.append(", ".join(authors))
    year = _year(src)
    if year:
        parts.append(f"({year})")
    title = _s(src.get("title")) or _s(src.get("canonical_id"))
    if title:
        parts.append(title.rstrip(".") + ".")
    venue = _s(src.get("venue"))
    if venue:
        parts.append(venue.rstrip(".") + ".")
    doi = _doi(src)
    link = f"https://doi.org/{doi}" if doi else _s(src.get("url")) or _s(src.get("pdf_url"))
    text = re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()
    if not text and not link:
        text = _s(src.get("canonical_id")) or "(untitled source)"
    return text, re.sub(r"\s+", "%20", link)


# Characters that would turn a title into markup inside a markdown document.
_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>])")


def _md_escape(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text)


_NOTICES = {
    "retracted": "GERİ ÇEKİLDİ / RETRACTED", "concern": "ENDİŞE BİLDİRİMİ / EXPRESSION OF CONCERN",
    "corrected": "DÜZELTME YAYIMLANDI / CORRECTED",
}


def _integrity_note(src: dict) -> str:
    """"" or e.g. "RETRACTED (https://doi.org/...)" for a source with a notice."""
    raw = (src or {}).get("integrity")
    try:
        raw = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return ""
    label = _NOTICES.get(raw.get("status") or "") if isinstance(raw, dict) else None
    if not label:
        return ""
    url = re.sub(r"\s+", "%20", _s(raw.get("notice_url")))
    return f"{label} ({url})" if url.startswith(("http://", "https://")) else label


def _reference_markdown(src: dict) -> str:
    text, link = _reference_parts(src)
    note = _integrity_note(src)
    # <...> keeps parentheses, underscores and a trailing dot inside the link.
    if link.startswith(("http://", "https://")):
        link = "<" + link.replace("<", "%3C").replace(">", "%3E") + ">"
    else:
        link = _md_escape(link)
    return (f"**{_md_escape(note)}** " if note else "") + f"{_md_escape(text)} {link}".strip()


def _reference_html(src: dict) -> str:
    text, link = _reference_parts(src)
    shown = _html.escape(link, quote=True)
    if link.startswith(("http://", "https://")):
        shown = f'<a href="{shown}">{shown}</a>'
    note = _html.escape(_integrity_note(src))
    return (f"<strong>{note}</strong> " if note else "") + f"{_html.escape(text)} {shown}".strip()


# --------------------------------------------------------------------------- #
# Reference numbering ([n] <-> source)
# --------------------------------------------------------------------------- #

def report_references(report: Optional[dict]) -> list[int]:
    """Parse a report row's persisted [n]->source-id mapping (the `ref_ids` JSON
    column) into a list of source ids in citation order (index 0 == marker [1]).

    Returns [] for older reports that predate the mapping, signalling callers to
    fall back to their prior (score-ordered) behaviour.
    """
    raw = (report or {}).get("ref_ids")
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[int] = []
    for x in raw:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            continue
    return out


def _grounding_summary(report: Optional[dict]) -> str:
    """A compact, language-neutral grounding line from a report's `grounding` JSON.

    Returns '' when the run predates verification or had no graded claims, so
    older/ungraded reports export exactly as before.
    """
    raw = (report or {}).get("grounding")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return ""
    if not isinstance(raw, dict):
        return ""
    try:
        graded = int(raw.get("graded") or 0)
        grounded = int(raw.get("grounded") or 0)
    except (TypeError, ValueError):
        return ""
    if graded <= 0:
        return ""
    pct = round(100 * grounded / graded)
    return f"Kanıt / Grounding: {grounded}/{graded} ({pct}%)"


_VERDICT_LABELS = {
    "supported": "destekleniyor / supported", "partial": "kısmen / partly supported",
    "unsupported": "desteklenmiyor / not supported", "unverifiable": "denetlenemedi / not checkable",
}
_SECOND_OPINION_HEADING = "İkinci görüş / Second opinion"


def _second_opinion(review: Optional[dict]) -> tuple[str, list[str]]:
    """(summary line, one line per disagreement) of a second opinion; ("", []) without one.

    ``review`` is ``{"model", "checked", "agreed", "disagreed", "splits": [{"text",
    "first", "second", "rationale"}]}``.
    """
    if not review or not review.get("checked"):
        return "", []
    summary = (
        f"{_s(review.get('model'))}: {review['checked']} iddia denetlendi / claims checked, "
        f"{review.get('agreed') or 0} aynı sonuç / same verdict, "
        f"{review.get('disagreed') or 0} farklı sonuç / different verdict."
    )
    lines = []
    for split in review.get("splits") or []:
        first, second = (_VERDICT_LABELS.get(split[k], split[k]) for k in ("first", "second"))
        reason = _s(split.get("rationale"))
        lines.append(f"{_s(split.get('text'))} — {first} → {second}" + (f": {reason}" if reason else ""))
    return summary, lines


def _numbered_refs(report: Optional[dict], sources: list[dict]) -> list[tuple[int, dict]]:
    """Pair each source with its true citation number n, in [n] order.

    When the report carries a [n]->source mapping, every entry keeps its real n
    (so the printed list lines up with the inline [n] markers in the body, even
    if a numbered source is absent from `sources` — that number is simply
    skipped rather than shifting the rest). Without a mapping (older reports) we
    fall back to numbering the given sources 1..k in their incoming order.
    """
    refs = report_references(report)
    if not refs:
        if _s((report or {}).get("ref_ids")) == "[]":
            return []  # the writer had no usable source, so there is nothing to list
        return list(enumerate(sources or [], 1))
    by_id: dict[Any, dict] = {}
    for s in sources or []:
        sid = s.get("id")
        if sid is not None and sid not in by_id:
            by_id[sid] = s
    out: list[tuple[int, dict]] = []
    for n, sid in enumerate(refs, 1):
        s = by_id.get(sid)
        if s is not None:
            out.append((n, s))
    return out


_MARKERS = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\](?!\()")
_NOT_CITED = "metinde alıntılanmadı / not cited in the text"


def _uncited(report: Optional[dict]) -> set[int]:
    """Numbers of the sources that were offered to the writer but not cited.

    They stay in the list with a remark: Markdown viewers count an ordered list
    themselves, so a gap would shift every number after it. Empty for older reports,
    whose numbers are only a guess.
    """
    text = _s((report or {}).get("markdown"))
    cited = {int(n) for m in _MARKERS.finditer(text) for n in m.group(1).split(",")}
    return set(range(1, len(report_references(report)) + 1)) - cited


# --------------------------------------------------------------------------- #
# Markdown report
# --------------------------------------------------------------------------- #

def report_to_markdown(report: Optional[dict], sources: list[dict], project: dict,
                       review: Optional[dict] = None) -> str:
    """Project title + root query, the report markdown, a second opinion if there is one
    (``review``, see ``_second_opinion``), then a references list.

    The references are numbered to match the inline [n] markers in the body when
    the report carries a [n]->source mapping (see ``_numbered_refs``).
    """
    project = project or {}
    sources = sources or []
    title = _s(project.get("title")) or _s(project.get("root_query")) or "Advanced Web Search Report"
    root_query = _s(project.get("root_query"))

    out: list[str] = [f"# {_md_escape(' '.join(title.split()))}", ""]
    if root_query and root_query != title:
        out.append("> " + _md_escape(root_query).replace("\n", "\n> "))
        out.append("")

    grounding = _grounding_summary(report)
    if grounding:
        out.append(f"> _{grounding}_")
        out.append("")

    body = _s((report or {}).get("markdown")) if report else ""
    if body:
        out.append(body)
        out.append("")

    opinion, splits = _second_opinion(review)
    if opinion:
        out += [f"## {_SECOND_OPINION_HEADING}", "", _md_escape(opinion), ""]
        if splits:
            out += [f"- {_md_escape(line)}" for line in splits] + [""]

    out.append("## Kaynaklar / References")
    out.append("")
    numbered = _numbered_refs(report, sources)
    if numbered:
        uncited = _uncited(report)
        for n, s in numbered:
            out.append(f"{n}. {_reference_markdown(s)}" + (f" _({_NOT_CITED})_" if n in uncited else ""))
    else:
        out.append("_—_")
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# HTML (print-friendly, self-contained)
# --------------------------------------------------------------------------- #

# The URL may hold one level of parentheses: .../wiki/Mercury_(planet)
_INLINE_LINK = re.compile(r"\[([^\]]+)\]\((https?://(?:[^\s()]|\([^\s()]*\))+)\)")
_STASHED = re.compile(r"\x00(\d+)\x00")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def _md_inline(text: str) -> str:
    """Escape HTML, then apply a tiny subset of inline markdown."""
    # Everything is escaped here once, quotes included, so a URL can go into an
    # attribute as it is.
    esc = _html.escape(_s(text).replace("\x00", ""), quote=True)
    urls: list[str] = []

    def _link(m: re.Match) -> str:
        # Keep the URL away from the emphasis rules below: it may contain "*".
        urls.append(m.group(2))
        return f'<a href="\x00{len(urls) - 1}\x00">{m.group(1)}</a>'

    esc = _INLINE_LINK.sub(_link, esc)
    esc = _BOLD.sub(r"<strong>\1</strong>", esc)
    esc = _ITALIC.sub(r"<em>\1</em>", esc)
    return _STASHED.sub(lambda m: urls[int(m.group(1))], esc)


_TABLE_SEP_CELL = re.compile(r"^:?-{1,}:?$")


def _split_row(s: str) -> list[str]:
    """Split a `| a | b |` markdown table row into trimmed cell strings."""
    s = s.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _is_table_sep(line: str) -> bool:
    """True for a GFM header-separator row like `|---|:--:|` (dashes + colons)."""
    s = line.strip()
    if "|" not in s or "-" not in s:
        return False
    cells = [c for c in _split_row(s) if c != ""]
    return bool(cells) and all(_TABLE_SEP_CELL.match(c) for c in cells)


def _render_table(header: list[str], rows: list[list[str]]) -> str:
    n = len(header)
    head = "".join(f"<th>{_md_inline(c)}</th>" for c in header)
    body = []
    for r in rows:
        cells = (r + [""] * n)[:n]  # pad/truncate ragged rows to the header width
        body.append("<tr>" + "".join(f"<td>{_md_inline(c)}</td>" for c in cells) + "</tr>")
    return (f'<table class="aws-table"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>')


def _md_to_html(md: str) -> str:
    """Minimal markdown -> HTML: headings, lists, GFM tables, blockquotes,
    paragraphs, links, hr.

    Not a full converter — just enough for a clean printable document. Tables and
    blockquotes are handled so structured report content survives the PDF/HTML
    export instead of leaking as raw `| … |` pipe syntax.
    """
    md = _s(md)
    if not md:
        return ""
    lines = md.splitlines()
    total = len(lines)
    html_lines: list[str] = []
    list_open: Optional[str] = None  # 'ul' | 'ol'
    para: list[str] = []

    def flush_para() -> None:
        if para:
            html_lines.append(f"<p>{_md_inline(' '.join(para))}</p>")
            para.clear()

    def close_list() -> None:
        nonlocal list_open
        if list_open:
            html_lines.append(f"</{list_open}>")
            list_open = None

    i = 0
    while i < total:
        line = lines[i].rstrip()
        stripped = line.strip()

        if not stripped:
            flush_para()
            close_list()
            i += 1
            continue

        # GFM table: a header row immediately followed by a separator row.
        if "|" in stripped and i + 1 < total and _is_table_sep(lines[i + 1]):
            flush_para()
            close_list()
            header = _split_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < total and lines[i].strip() and "|" in lines[i]:
                rows.append(_split_row(lines[i].strip()))
                i += 1
            html_lines.append(_render_table(header, rows))
            continue

        # Blockquote: one or more consecutive '>' lines.
        if stripped.startswith(">"):
            flush_para()
            close_list()
            quote: list[str] = []
            while i < total and lines[i].strip().startswith(">"):
                quote.append(re.sub(r"^\s*>\s?", "", lines[i]).strip())
                i += 1
            text = " ".join(q for q in quote if q)
            html_lines.append(f"<blockquote>{_md_inline(text)}</blockquote>")
            continue

        h = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if h:
            flush_para()
            close_list()
            level = len(h.group(1))
            html_lines.append(f"<h{level}>{_md_inline(h.group(2))}</h{level}>")
            i += 1
            continue

        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            flush_para()
            close_list()
            html_lines.append("<hr/>")
            i += 1
            continue

        ol = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        ul = re.match(r"^[-*+]\s+(.*)$", stripped)
        if ol or ul:
            flush_para()
            want = "ol" if ol else "ul"
            if list_open != want:
                close_list()
                html_lines.append(f"<{want}>")
                list_open = want
            content = (ol or ul).group(1)
            html_lines.append(f"<li>{_md_inline(content)}</li>")
            i += 1
            continue

        # plain paragraph text (accumulate)
        close_list()
        para.append(stripped)
        i += 1

    flush_para()
    close_list()
    return "\n".join(html_lines)


_HTML_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  font-family: Georgia, 'Times New Roman', serif;
  color: #1a1a1a;
  background: #fff;
  line-height: 1.6;
  max-width: 46rem;
  margin: 2.5rem auto;
  padding: 0 1.5rem;
}
h1 { font-size: 1.9rem; line-height: 1.25; margin: 0 0 .25rem; }
h2 { font-size: 1.4rem; margin: 2rem 0 .6rem; border-bottom: 1px solid #ddd; padding-bottom: .25rem; }
h3 { font-size: 1.15rem; margin: 1.5rem 0 .4rem; }
p { margin: .8rem 0; }
a { color: #14507a; }
ul, ol { margin: .8rem 0 .8rem 1.4rem; padding: 0; }
li { margin: .25rem 0; }
hr { border: 0; border-top: 1px solid #ddd; margin: 2rem 0; }
blockquote { margin: 1rem 0; padding: .25rem 0 .25rem 1rem; border-left: 3px solid #ccc; color: #555; font-style: italic; }
blockquote.aws-disagree { border-left-color: #b0413e; color: #7a2e2c; }
table.aws-table { border-collapse: collapse; width: 100%; margin: 1.2rem 0; font-size: .9rem; }
table.aws-table th, table.aws-table td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; vertical-align: top; }
table.aws-table th { background: #f3f3f3; font-weight: bold; }
table.aws-table tr:nth-child(even) td { background: #fafafa; }
.aws-subtitle { color: #555; font-style: italic; margin: 0 0 1.5rem; }
.aws-grounding { color: #14507a; font-size: .85rem; margin: 0 0 1rem; }
.aws-refs { margin-top: 2.5rem; }
.aws-refs ol { font-size: .95rem; }
.aws-refs li { margin: .5rem 0; word-break: break-word; }
.aws-footer { margin-top: 3rem; padding-top: 1rem; border-top: 1px solid #eee; color: #888; font-size: .8rem; }
@media print {
  body { margin: 0; max-width: none; font-size: 11pt; }
  a { color: #000; text-decoration: none; }
  h2 { page-break-after: avoid; }
  li, p { page-break-inside: avoid; }
  .aws-footer { display: none; }
}
""".strip()


# Its hash is in the page's Content-Security-Policy, see api/routes_export.py.
PRINT_SCRIPT = (
    "window.addEventListener('load',function(){"
    "setTimeout(function(){window.print();},350);});"
)


def to_html(
    report: Optional[dict],
    sources: list[dict],
    project: dict,
    auto_print: bool = False,
    review: Optional[dict] = None,
) -> str:
    """A self-contained, print-friendly HTML document (Ctrl+P -> PDF).

    When ``auto_print`` is True a tiny script is injected before ``</body>`` so
    the page opens the browser's print dialog automatically once loaded — the
    user then picks "Save as PDF". The page is otherwise unchanged.
    """
    project = project or {}
    sources = sources or []
    title = _s(project.get("title")) or _s(project.get("root_query")) or "Advanced Web Search Report"
    root_query = _s(project.get("root_query"))
    # Signal the actual report language to screen readers / spell-checkers.
    doc_lang = _s((report or {}).get("language")) or "tr"

    body_md = _s((report or {}).get("markdown")) if report else ""
    body_html = _md_to_html(body_md) if body_md else "<p><em>No report available.</em></p>"

    subtitle = ""
    if root_query and root_query != title:
        subtitle = f'<p class="aws-subtitle">{_html.escape(root_query)}</p>'

    numbered = _numbered_refs(report, sources)
    if numbered:
        # `value="n"` pins each entry to its true citation number so the printed
        # list lines up with the inline [n] markers (and survives any skips).
        uncited = _uncited(report)
        refs = "\n".join(
            f'<li value="{n}">{_reference_html(s)}'
            + (f" <em>({_NOT_CITED})</em>" if n in uncited else "") + "</li>"
            for n, s in numbered
        )
        refs_html = f"<ol>{refs}</ol>"
    else:
        refs_html = "<p><em>—</em></p>"

    consensus = _s((report or {}).get("consensus_summary")) if report else ""
    consensus_html = (
        f'<blockquote>{_md_inline(consensus)}</blockquote>' if consensus else ""
    )

    disagreements = _s((report or {}).get("disagreements")) if report else ""
    # No hardcoded label (the report may be in any language); the red-bordered
    # style distinguishes it from the consensus blockquote.
    disagreements_html = (
        f'<blockquote class="aws-disagree">{_md_inline(disagreements)}</blockquote>'
        if disagreements else ""
    )

    grounding_summary = _grounding_summary(report)
    grounding_html = (
        f'<p class="aws-grounding">{_html.escape(grounding_summary)}</p>'
        if grounding_summary else ""
    )

    opinion, splits = _second_opinion(review)
    opinion_html = (
        f'<section>\n<h2>{_SECOND_OPINION_HEADING}</h2>\n<p>{_html.escape(opinion)}</p>\n'
        + ("<ul>" + "".join(f"<li>{_html.escape(line)}</li>" for line in splits) + "</ul>\n"
           if splits else "")
        + "</section>"
    ) if opinion else ""

    auto_print_script = f"<script>{PRINT_SCRIPT}</script>" if auto_print else ""

    return f"""<!doctype html>
<html lang="{_html.escape(doc_lang, quote=True)}">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_html.escape(title)}</title>
<style>
{_HTML_CSS}
</style>
</head>
<body>
<h1>{_html.escape(title)}</h1>
{subtitle}
{grounding_html}
{consensus_html}
{disagreements_html}
<article>
{body_html}
</article>
{opinion_html}
<section class="aws-refs">
<h2>Kaynaklar / References</h2>
{refs_html}
</section>
<footer class="aws-footer">Advanced Web Search &middot; {len(sources)} source(s)</footer>
{auto_print_script}
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# Single-source citation
# --------------------------------------------------------------------------- #

def single_citation(src: dict, fmt: str) -> str:
    """Render one source as a `bibtex` or `ris` citation string."""
    src = src or {}
    fmt = (fmt or "").lower().strip()
    if fmt == "ris":
        return to_ris([src])
    # default to bibtex for anything else
    return to_bibtex([src])
