"""Extraction of JSON from the many shapes models wrap it in."""

from __future__ import annotations

import time

import pytest

from advanced_web_search.llm.json_extract import extract_json

OBJ = {"a": 1, "b": ["x", "y"]}
RAW = '{"a": 1, "b": ["x", "y"]}'


@pytest.mark.parametrize("text", [
    RAW,
    f"  \n{RAW}\n ",
    f"\ufeff{RAW}",
    f"```json\n{RAW}\n```",
    f"```\n{RAW}\n```",
    f"```JSON {RAW}```",
    f"```json\n{RAW}",                                   # fence never closed
    f"Here is the result:\n\n```json\n{RAW}\n```\nHope this helps!",
    f"Sure! {RAW}",
    f"{RAW}\n\nLet me know if you need [more] detail.",
    f"{RAW}{RAW}",
    f"<think>maybe {{\"a\": 9}}?</think>{RAW}",
    f"<think>\nfirst [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]\n</think>\n```json\n{RAW}\n```",
    f"<THINKING>hm</THINKING> {RAW}",
    f"reasoning without an opening tag {{\"a\": 9}} </think> {RAW}",
    f"As shown in [1] and [2][3]: {RAW}",
    f"Using the shape {{see below}} [n], the answer is {RAW}",
    f"Schema: {{\"a\": int, \"b\": [str, ...]}}\nAnswer: {RAW}",
    f"Result {{{RAW}",                                   # stray bracket in prose
    f"[Note: the answer is {RAW}]",
])
def test_finds_the_object(text):
    assert extract_json(text) == OBJ


@pytest.mark.parametrize("text, value", [
    ("```json\n[1, 2]\n```", [1, 2]),
    ("[]", []),
    ("{}", {}),
    # structure inside strings is data
    ('{"q": "use } and ] and \\" freely", "n": 1}', {"q": 'use } and ] and " freely', "n": 1}),
    ('{"md": "```json\\n{\\"x\\": 1}\\n```"}', {"md": '```json\n{"x": 1}\n```'}),
    ('{"t": "<think>kept</think>"}', {"t": "<think>kept</think>"}),
    ('ok: {"t": "a </think> b", "n": 1}', {"t": "a </think> b", "n": 1}),
    # raw line breaks inside a string
    ('{"t": "line one\nline two"}', {"t": "line one\nline two"}),
    ('{"soru": "Neden İstanbul?"}', {"soru": "Neden İstanbul?"}),
])
def test_values(text, value):
    assert extract_json(text) == value


def test_choice_between_several_values():
    # the longest one is the answer, not a fragment quoted next to it
    assert extract_json('e.g. {"a": 1}. Full: {"a": 1, "b": 2}') == {"a": 1, "b": 2}
    assert extract_json('Full: {"a": 1, "b": 2}, where {"a": 1}') == {"a": 1, "b": 2}
    # equally long: the last one (a correction)
    assert extract_json('{"a": 1} sorry, {"a": 2}') == {"a": 2}
    # a fenced value beats an unfenced one
    assert extract_json('{"draft": "long long text"}\n```json\n{"a": 1}\n```') == {"a": 1}


@pytest.mark.parametrize("text", [
    "", None, "   ", "no json here", "42", '"text"', "null",
    "[see below]", "{placeholder}",
    '{"a": 1, "b": ',
    'Based on [1] and [2, 3]: {"claims": [{"text": "a", "n": 1}, {"text": "b',  # not [2, 3]
    'Based on [1] and [2, 3]: {"claims": [{"text": "a", "n": 1},,]}',
    '```json\n{"a": 1,\n```',
    # A truncated list must not come back as its first or last element.
    '[{"q": "one"}, {"q": "two"}, {"q": "th',
    '```json\n{"items": [{"q": "one"}, {"q": "two"}], "x',
    # cut off while still thinking
    '<think>the answer could be {"a": 1}',
])
def test_nothing_usable(text):
    assert extract_json(text) is None


def test_hostile_input_is_not_slow_and_does_not_raise():
    started = time.monotonic()
    for text in ("[" * 100_000, "{" * 5_000, '[x ' * 3_000, "```" * 20_000, '{"a":' * 50_000):
        assert extract_json(text) is None
    assert time.monotonic() - started < 5
