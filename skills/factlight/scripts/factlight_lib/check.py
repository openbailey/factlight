"""Verify proposed verdicts. A verdict can be lowered here, never raised."""

from __future__ import annotations

import json
from pathlib import Path

from . import InputError
from .documents import SheetSource, Source
from .numbers import list_numbers, missing_numbers, states_numbers
from .text import find_all, normalize, one_line

VERDICTS = ("supported", "contradicted", "no_source")  # what the agent may propose
RESULTS = ("supported", "contradicted", "unconfirmed", "no_source")  # unconfirmed: a check failed
MIN_QUOTE_CHARS = 8
MIN_QUOTE_CHARS_CJK = 6  # one Hangul or Han character carries more than one Latin letter


def load_claims(path: Path) -> list[dict]:
    try:
        claims = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as error:
        raise InputError(f"cannot read {path}: {error}") from error
    claims = claims.get("claims") if isinstance(claims, dict) else claims
    if not isinstance(claims, list) or not claims:
        raise InputError("claims.json must hold a non-empty list of claims")
    for n, claim in enumerate(claims, 1):
        if not isinstance(claim, dict) or not isinstance(claim.get("text"), str) or not claim["text"].strip():
            raise InputError(f"claim {n}: 'text' is required")
        if claim.get("verdict") not in VERDICTS:
            raise InputError(f"claim {n}: 'verdict' must be one of {', '.join(VERDICTS)}")
        calc, count = claim.get("calc"), claim.get("count")
        claim["calc"] = [calc] if isinstance(calc, str) else calc or []
        for key, value in (("calc", claim["calc"]), ("count", count or [])):
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise InputError(f"claim {n}: {key!r} must be a list of texts")
        for key in ("reason", "correction"):
            if claim.get(key) is not None and not isinstance(claim[key], str):
                raise InputError(f"claim {n}: {key!r} must be text")
        evidence = claim.get("evidence") or []
        if not isinstance(evidence, list):
            raise InputError(f"claim {n}: 'evidence' must be a list")
        for item in evidence:
            if not isinstance(item, dict) or not isinstance(item.get("source"), str):
                raise InputError(f"claim {n}: each evidence item needs 'source'")
            quote, cells = item.get("quote"), item.get("cells")
            if not (isinstance(quote, str) or (isinstance(cells, list) and cells and all(isinstance(c, str) for c in cells))):
                raise InputError(f"claim {n}: each evidence item needs 'quote', or 'cells' for a spreadsheet")
        claim["evidence"], claim["id"] = evidence, n
    return claims


def _locate(item: dict, sources: dict[str, Source]) -> tuple[dict | None, str]:
    """Find one evidence item in its source. Returns the located item, or why it was not found."""
    name, page = item["source"], item.get("page", 1)
    source = sources.get(name)
    if source is None:
        return None, f"There is no readable source named {name!r}."
    if type(page) is not int or not 1 <= page <= len(source):
        return None, f"{name} has no page {page} (1-{len(source)})."
    found = {"source": name, "page": page, "label": source.label(page), "against": bool(item.get("against"))}
    if isinstance(source, SheetSource):
        if "cells" not in item:
            return None, f"{name} is a spreadsheet: give 'cells', not 'quote'."
        cells = [source.cell(page, address) for address in item["cells"]]
        if None in cells:
            empty = [a for a, c in zip(item["cells"], cells) if c is None]
            return None, f"No value in {', '.join(empty)} of {name} ({source.label(page)})."
        return {**found, "quotes": [value for _, _, value in cells], "quote": " · ".join(v for _, _, v in cells),
                "grid": source.grid(page, [(r, c) for r, c, _ in cells])}, ""
    if "quote" not in item:
        return None, f"{name} is not a spreadsheet: give 'quote', not 'cells'."
    quote, text = item["quote"], source.text(page)
    short = normalize(quote)[0]
    if len(short) < (MIN_QUOTE_CHARS if short.isascii() else MIN_QUOTE_CHARS_CJK):
        return None, f"Quote {quote!r} is too short to identify a passage."
    hits = find_all(quote, text)
    if not hits:
        other = next((p for p in range(1, len(source) + 1) if p != page and find_all(quote, source.text(p))), None)
        return None, f"Quote not found on {name} page {page}." + (f" It is on page {other}." if other else "")
    # From here on use the document's own characters, never the agent's copy of them.
    actual = one_line(text[slice(*hits[0])])
    return {**found, "quotes": [actual], "quote": actual, "marks": source.marks(page, *hits[0])}, ""


def check_claim(claim: dict, sources: dict[str, Source]) -> dict:
    """Returns the final verdict with located evidence and notes."""
    verdict, evidence, notes, checks = claim["verdict"], [], [], []
    for item in claim["evidence"]:
        found, problem = _locate(item, sources)
        evidence.append(found) if found else notes.append(problem)
    quotes = [q for e in evidence if not e["against"] for q in e["quotes"]]
    counted = list({normalize(c)[0]: c for c in claim.get("count") or []}.values())
    absent = [c for c in counted if not any(find_all(c, q) for q in quotes)]
    if verdict != "no_source" and (notes or not quotes or absent):
        verdict = "unconfirmed"
        notes += [f"Counted but not in the evidence: {', '.join(absent)}."] if absent else []
        notes = notes or ["No evidence was given."]

    def missing_from_evidence(text: str) -> str:
        missing, problem = missing_numbers(text, quotes, claim.get("calc"), len(counted))
        if not (missing or problem):
            return ""
        return f"{problem or 'not in the evidence: ' + ', '.join(missing)}. Numbers read there: {list_numbers(quotes)}."

    if verdict == "supported":
        if problem := missing_from_evidence(claim["text"]):
            verdict = "unconfirmed"
            notes.append(problem[0].upper() + problem[1:])
        elif states_numbers(claim["text"]):
            checks.append("numbers")
    correction = claim.get("correction") if verdict == "contradicted" else None
    if correction and (problem := missing_from_evidence(correction)):
        notes.append(f"Correction dropped: {problem}")
        correction = None
    return {"id": claim["id"], "text": claim["text"], "verdict": verdict, "proposed": claim["verdict"],
            "reason": claim.get("reason") or "", "correction": correction,
            "calc": claim.get("calc") or [], "count": counted,
            "conflict": verdict != "no_source" and any(e["against"] for e in evidence),
            "evidence": evidence, "checks": checks, "notes": notes}
