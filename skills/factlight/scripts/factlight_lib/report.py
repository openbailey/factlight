"""Turn the report into HTML with a marker around every claim."""

from __future__ import annotations

import re
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

from . import InputError
from .documents import READERS, TextSource, decode, plain, read_source
from .numbers import numbers_in
from .text import find_all

_ABBREVIATIONS = r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)(?<!\bU\.S)(?<!\bU\.K)(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bNo)(?<!\bet al)(?<!\bapprox)"
_SENTENCE_END = re.compile(_ABBREVIATIONS + r"(?<=[.!?。])\s+|(?<=。)")
_REFERENCE = re.compile(r"https?://\S+|\[\^?\d+(?:\s*[,\u2013-]\s*\d+)*\]")  # a link or a citation mark states no fact


def read_report(path: Path) -> str:
    """The report as Markdown. Other formats are converted."""
    if not path.is_file():
        raise InputError(f"report not found: {path}")
    if path.suffix.lower() in (".md", ".markdown"):
        return decode(path.read_bytes())
    source = read_source(path.name, path) if path.suffix.lower() in READERS else None
    if not isinstance(source, TextSource):
        raise InputError(f"a report must be .md, .txt, .docx, .pptx, .hwpx or .html, not {path.suffix or 'this type'}")
    out, columns = [], 0
    for _, blocks in source.pages:
        for block in blocks:
            cells = [_escape(c) for c in block.cells]
            if block.kind == "row":
                if not columns:
                    columns = len(cells)
                    out += ["", "| " + " | ".join(cells) + " |", "|" + " --- |" * columns]
                else:
                    cells = (cells + [""] * columns)[:max(columns, len(cells))]
                    out.append("| " + " | ".join(cells[:columns - 1] + [" ".join(cells[columns - 1:])]) + " |")
                continue
            columns = 0
            out += ["", ("## " if block.kind == "heading" else "") + cells[0]]
    return "\n".join(out).strip() + "\n"


def _escape(text: str) -> str:
    text = re.sub(r"([\\`*_\[\]<>|~])", r"\\\1", text)
    return re.sub(r"^(\s*)([#+-]|\d+[.)](?=\s))", lambda m: m[1] + m[2][:-1] + "\\" + m[2][-1], text)


def _mark(inline: Token, spans: list[tuple[int, int, int]], verdicts: dict[int, str]) -> None:
    """Wrap [start, end) plain-text ranges of one inline token in claim markers."""
    out, at = [], 0
    for token in inline.children or []:
        if token.type in ("softbreak", "hardbreak"):
            at += 1
            out.append(token)
            continue
        if token.type not in ("text", "code_inline"):
            out.append(token)
            continue
        begin, finish = at, at + len(token.content)
        cuts = sorted({begin, finish, *(p for s, e, _ in spans for p in (s, e) if begin < p < finish)})
        for a, b in zip(cuts, cuts[1:]):
            piece = Token(token.type, token.tag, 0, content=token.content[a - begin:b - begin], markup=token.markup)
            owner = next((c for s, e, c in spans if s <= a and b <= e), None)
            if owner is None:
                out.append(piece)
            else:
                out.append(Token("html_inline", "", 0, content=f'<span class="claim {verdicts[owner]}" data-claim="{owner}">'))
                out.append(piece)
                out.append(Token("html_inline", "", 0, content="</span>"))
        at = finish
    inline.children = out


def render_report(markdown: str, results: list[dict]) -> tuple[str, list[str], list[dict]]:
    """Returns HTML with claim markers, claims that were not found, and sentences with unchecked numbers."""
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    parser.disable("image")  # a report must not load remote files
    tokens = parser.parse(markdown)
    blocks = [(t, plain(t), k > 0 and tokens[k - 1].type == "heading_open")
              for k, t in enumerate(tokens) if t.type == "inline"]
    spans: dict[int, list[tuple[int, int, int]]] = {}
    verdicts = {r["id"]: r["verdict"] for r in results}

    def place(result: dict) -> bool:
        formatted = "".join(plain(t) for t in parser.parseInline(result["text"]))
        for wanted in dict.fromkeys((formatted, result["text"])):
            for k, (_, text, _) in enumerate(blocks):
                for start, end in find_all(wanted, text):
                    if all(end <= s or e <= start for s, e, _ in spans.get(k, [])):
                        spans.setdefault(k, []).append((start, end, result["id"]))
                        return True
        return False

    # Longest first, so that a short claim cannot take the place of a longer one that contains it.
    lost = [r["text"] for r in sorted(results, key=lambda r: -len(r["text"])) if not place(r)]
    unchecked = []
    for k, (token, text, heading) in enumerate(blocks):
        taken, at = spans.get(k, []), 0
        for sentence in [] if heading else filter(None, _SENTENCE_END.split(text)):
            start = text.index(sentence, at)
            at = start + len(sentence)
            rest = "".join(" " if any(s <= i < e for s, e, _ in taken) else c for i, c in enumerate(sentence, start))
            rest = _REFERENCE.sub(lambda m: " " * len(m[0]), rest)
            if (left := numbers_in(rest)) and any(c.isalpha() for c in _REFERENCE.sub("", sentence)):
                unchecked.append({"sentence": sentence.strip(), "numbers": [n.text for n in left]})
        if taken:
            _mark(token, taken, verdicts)
    return parser.renderer.render(tokens, parser.options, {}), lost, unchecked


def title_of(markdown: str, fallback: str) -> str:
    tokens = MarkdownIt("commonmark", {"html": False}).parse(markdown)
    return next((plain(tokens[k + 1]) for k, t in enumerate(tokens) if t.type == "heading_open"), "") or fallback


def language_of(markdown: str) -> str:
    letters = [c for c in markdown if c.isalpha()]
    return "ko" if letters and sum("가" <= c <= "힣" for c in letters) > 0.2 * len(letters) else "en"
