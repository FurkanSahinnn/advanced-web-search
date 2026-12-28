"""
Pull a JSON object/array out of a model's reply.

Models (and agent CLIs in particular) wrap JSON in code fences, prefix it with a
``<think>`` block, surround it with prose or append a remark. The scanner below
walks the text once and only looks at TOP-LEVEL values, so brackets, fences and
tags inside a JSON string are never mistaken for structure.
"""

from __future__ import annotations

import json
import re
from typing import Any

# strict=False accepts raw newlines/tabs inside strings, which models emit often.
_DECODER = json.JSONDecoder(strict=False)

# The next thing worth looking at: a reasoning tag or an opening bracket.
_TOKEN = re.compile(
    r"<(?P<close>/)?(?P<tag>think|thinking|reasoning|thought)\b[^<>]*>|[\[{]", re.I
)
# Does an opening bracket start something that is meant to be JSON (as opposed to
# prose like "[see below]" or "{placeholder}")?
_LOOKS_JSON = re.compile(r'\{\s*["}]|\[\s*(?:[\[{"\]\-\d]|(?:true|false|null)\b)')
_FENCE_BEFORE = re.compile(r"```[\w-]*\s*$")


def _balanced_end(text: str, start: int) -> int | None:
    """Index just past the bracket matching ``text[start]``, or None."""
    depth = 0
    in_string = escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                return i + 1
    return None


def extract_json(text: str | None) -> Any:
    """The JSON object/array in ``text``, or None.

    Among several top-level values a fenced one beats an unfenced one, then the
    longest wins, then the last. A value cut off mid-way yields None instead of
    one of its inner fragments or of a "[1]" from the sentence before it, so the
    caller retries rather than silently working with a small part of the answer.
    """
    text = (text or "").strip().lstrip("\ufeff")
    if not text:
        return None

    found: list[tuple[bool, int, Any]] = []  # (fenced, length, value)
    broken = 0  # length of the longest unreadable value after the last one found
    pos = 0
    while m := _TOKEN.search(text, pos):
        pos = m.end()
        if m["tag"]:
            if m["close"]:
                # Some chat templates drop the opening tag: everything so far was
                # reasoning, not the answer.
                found.clear()
                broken = 0
                continue
            end = re.compile(rf"</{m['tag']}\s*>", re.I).search(text, pos)
            if end is None:
                break  # cut off while still reasoning
            pos = end.end()
            continue

        start = m.start()
        try:
            value, end_at = _DECODER.raw_decode(text, start)
        except (ValueError, RecursionError):
            if _LOOKS_JSON.match(text, start):
                end_at = _balanced_end(text, start)
                broken = max(broken, (end_at or len(text)) - start)
                if end_at is None:
                    break  # truncated: what follows is inside the broken value
                pos = end_at
            continue
        pos = end_at
        fenced = bool(_FENCE_BEFORE.search(text[max(0, start - 40):start]))
        found.append((fenced, end_at - start, value))
        broken = 0

    best: tuple[bool, int, Any] | None = None
    for cand in found:
        if best is None or cand[:2] >= best[:2]:
            best = cand
    if best is None or (broken > best[1] and not best[0]):
        return None
    return best[2]
