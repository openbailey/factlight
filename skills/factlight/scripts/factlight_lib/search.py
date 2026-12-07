"""Find passages for the agent: words across line breaks, or a number in any notation."""

from __future__ import annotations

import re

from openpyxl.utils import get_column_letter

from .documents import SheetSource, Source
from .numbers import matches, numbers_in, spelled_numbers
from .text import find_all, one_line

CONTEXT = 110


def search(sources: dict[str, Source], query: str, limit: int) -> dict:
    """A query that is only a number ("34%") also finds "thirty-four percent" and rounded values."""
    stated = numbers_in(query) or spelled_numbers(query)
    number = stated[0] if len(stated) == 1 and stated[0].text == query.strip() else None
    hits, total = [], 0
    for name, source in sources.items():
        for page in range(1, len(source) + 1):
            for hit in _in_sheet(source, page, query, number) if isinstance(source, SheetSource) else _in_text(source, page, query, number):
                total += 1
                if len(hits) < limit:
                    hits.append({"source": name, "page": page, **hit})
    return {"total": total, "hits": hits}


def _fits(number, text: str) -> bool:
    return any(matches(number, n) for n in (*numbers_in(text), *spelled_numbers(text)))


def _in_text(source: Source, page: int, query: str, number) -> list[dict]:
    text = source.text(page)
    spans = find_all(query, text)
    if number:
        for n in {n.text for n in (*numbers_in(text), *spelled_numbers(text)) if matches(number, n)}:
            spans += [s for s in find_all(n, text) if s not in spans]
    out, last = [], -CONTEXT
    for start, end in sorted(spans):
        if start - last >= CONTEXT:  # one hit per neighbourhood
            out.append({"text": one_line(text[max(0, start - CONTEXT):end + CONTEXT])})
            last = start
    return out


def _in_sheet(source: SheetSource, page: int, query: str, number) -> list[dict]:
    wanted = re.sub(r"\s+", " ", query).casefold()
    return [{"cell": f"{get_column_letter(c)}{r}", "text": value} for (r, c), value in sorted(source.sheets[page - 1][1].items())
            if wanted in value.casefold() or (number and _fits(number, value))]
