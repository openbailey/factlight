"""Find a quote in a text while ignoring differences that do not change its meaning."""

from __future__ import annotations

import re
import unicodedata

_CHAR_MAP = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
})
INVISIBLE = {"­", "￾", "�", "​", "﻿", "\x00", "\x02"}


def visible(text: str) -> str:
    return "".join(c for c in text if c not in INVISIBLE)


def one_line(text: str) -> str:
    # Keep no-break spaces: "610\u00a0000" is one number.
    return re.sub(r"[^\S\u00a0\u202f]+", " ", visible(text)).strip()


def normalize(text: str) -> tuple[str, list[int]]:
    """Fold case, typography, whitespace and word-break hyphens. Returns text and index map."""
    chars: list[str] = []
    index: list[int] = []
    for i, raw in enumerate(text):
        if raw in INVISIBLE or raw.isspace():
            continue
        for ch in unicodedata.normalize("NFKC", raw).translate(_CHAR_MAP).casefold():
            if not ch.isspace():
                chars.append(ch)
                index.append(i)
    keep = [
        k for k, ch in enumerate(chars)
        if not (ch == "-" and 0 < k < len(chars) - 1 and chars[k - 1].isalpha() and chars[k + 1].isalpha())
    ]
    return "".join(chars[k] for k in keep), [index[k] for k in keep]


def _splits_token(text: str, start: int, end: int) -> bool:
    """True when [start, end) begins or ends inside a word or number ("3%" inside "13%")."""
    def joined(a: int, b: int) -> bool:
        if a < 0 or b >= len(text):
            return False
        x, y = text[a], text[b]
        if x.isdigit() and y.isdigit():
            return True
        if x.isalpha() and y.isalpha() and x.isascii() and y.isascii():
            return True
        if x in ".," and y.isdigit():
            return a > 0 and text[a - 1].isdigit()
        if x.isdigit() and y in ".,":
            return b + 1 < len(text) and text[b + 1].isdigit()
        return False
    return joined(start - 1, start) or joined(end - 1, end)


def find_all(needle: str, haystack: str) -> list[tuple[int, int]]:
    """Every occurrence of needle in haystack, as [start, end) offsets into haystack."""
    want, _ = normalize(needle)
    have, index = normalize(haystack)
    hits, at = [], have.find(want) if want else -1
    while at != -1:
        start, end = index[at], index[at + len(want) - 1] + 1
        if not _splits_token(haystack, start, end):
            hits.append((start, end))
        at = have.find(want, at + 1)
    return hits
