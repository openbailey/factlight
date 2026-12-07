"""Read every supported file format into one model.

A Source has numbered pages (PDF pages, slides, sheets or parts of a text). Each page has text to
search, and can draw itself with a range highlighted. Add a format by adding a reader to READERS.
"""

from __future__ import annotations

import base64
import csv
import io
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from xml.etree import ElementTree

import openpyxl
import pypdfium2 as pdfium
from markdown_it import MarkdownIt
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
from PIL import Image

from . import InputError
from .text import INVISIBLE, one_line, visible

PART_CHARS = 4000
MAX_XML = 200_000_000  # refuse zip bombs


@dataclass(frozen=True)
class Block:
    kind: str  # "heading", "text" or "row"
    cells: tuple[str, ...]


class Source:
    """Base class. Pages are numbered from 1."""
    kind = "text"

    def __init__(self, name: str):
        self.name = name

    def __len__(self) -> int: raise NotImplementedError
    def text(self, page: int) -> str: raise NotImplementedError
    def label(self, page: int) -> str: raise NotImplementedError
    def view(self, page: int) -> dict: raise NotImplementedError
    def marks(self, page: int, start: int, end: int) -> list: raise NotImplementedError
    def unreadable_pages(self) -> list[int]: return []


# ---------------------------------------------------------------- PDF

class PdfSource(Source):
    kind = "image"

    def __init__(self, name: str, path: Path):
        super().__init__(name)
        self.pdf = pdfium.PdfDocument(path)
        self._text: dict[int, str] = {}
        self._boxes: dict[int, list[int]] = {}  # text offset -> character index in the PDF

    def __len__(self) -> int:
        return len(self.pdf)

    def label(self, page: int) -> str:
        return f"page {page}"

    def text(self, page: int) -> str:
        if page not in self._text:
            textpage = self.pdf[page - 1].get_textpage()
            count = textpage.count_chars()
            text = textpage.get_text_range() if count else ""
            if len(text) != count:  # keep one character per box index
                text = "".join((textpage.get_text_range(i, 1) or "\x00")[0] for i in range(count))
            # Set raised digits apart, or the year 1900 with footnote 6 reads as 19006.
            chars, boxes = [], []
            for i, ch in enumerate(text):
                if ch.isdigit() and i and text[i - 1].isalnum() and self._is_raised(textpage, i):
                    chars.append(" ")
                    boxes.append(i)
                chars.append(ch)
                boxes.append(i)
            self._text[page], self._boxes[page] = "".join(chars), boxes
        return self._text[page]

    @staticmethod
    def _is_raised(textpage: pdfium.PdfTextPage, i: int) -> bool:
        _, bottom, _, top = textpage.get_charbox(i, loose=True)
        _, before_bottom, _, before_top = textpage.get_charbox(i - 1, loose=True)
        height = before_top - before_bottom
        return top - bottom < 0.85 * height and bottom > before_bottom + 0.1 * height

    def unreadable_pages(self) -> list[int]:
        return [p for p in range(1, len(self) + 1) if not self.text(p).strip() and not self._is_blank(p)]

    def _is_blank(self, page: int) -> bool:
        bands = self.pdf[page - 1].render(scale=0.5).to_pil().convert("RGB").getextrema()
        return all(high - low < 8 for low, high in bands)

    def marks(self, page: int, start: int, end: int) -> list[list[float]]:
        """Line boxes as percentages [left, top, width, height] of the page."""
        pdf_page = self.pdf[page - 1]
        textpage, text = pdf_page.get_textpage(), self.text(page)
        lines: list[list[float]] = []
        for i in range(start, end):
            if text[i].isspace() or text[i] in INVISIBLE:
                continue
            left, top, right, bottom = self._to_view(pdf_page, textpage.get_charbox(self._boxes[page][i], loose=True))
            last = lines[-1] if lines else None
            if last:
                overlap = min(last[3], bottom) - max(last[1], top)
                height = min(last[3] - last[1], bottom - top)
                if overlap > 0.5 * height and -1 < left - last[2] < 6:
                    last[:] = [min(last[0], left), min(last[1], top), max(last[2], right), max(last[3], bottom)]
                    continue
            lines.append([left, top, right, bottom])
        return [[round(v, 3) for v in (l, t, r - l, b - t)] for l, t, r, b in lines]

    @staticmethod
    def _to_view(page: pdfium.PdfPage, box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        """PDF canvas box -> (left, top, right, bottom) percentages of the page as shown."""
        cl, cb, cr, ct = page.get_bbox()  # unlike get_cropbox(), this follows inherited sizes
        xs = [(x - cl) / (cr - cl) * 100 for x in (box[0], box[2])]
        ys = [(ct - y) / (ct - cb) * 100 for y in (box[3], box[1])]
        xs, ys = {0: (xs, ys), 90: ([100 - y for y in ys], xs),
                  180: ([100 - x for x in xs], [100 - y for y in ys]),
                  270: (ys, [100 - x for x in xs])}[page.get_rotation()]
        return min(xs), min(ys), max(xs), max(ys)

    def view(self, page: int) -> dict:
        pdf_page = self.pdf[page - 1]
        picture = pdf_page.render(scale=min(2.0, 1800 / max(pdf_page.get_size()))).to_pil().convert("RGB")
        # Lossless with 16 steps per color channel halves pages of text. Photos stay smaller with lossy compression.
        steps = picture.point([round(v / 17) * 17 for v in range(256)] * 3)
        data = base64.b64encode(min(_webp(picture, quality=78), _webp(steps, lossless=True, quality=60), key=len)).decode()
        return {"kind": "image", "src": f"data:image/webp;base64,{data}", "width": picture.width, "height": picture.height}


def _webp(picture: Image.Image, **options) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, "WEBP", method=4, **options)
    return buffer.getvalue()


# ---------------------------------------------------------------- flowing text

class TextSource(Source):
    """Word, slides, web pages, Markdown and plain text."""

    def __init__(self, name: str, pages: list[tuple[str, list[Block]]]):
        super().__init__(name)
        self.pages = pages

    def __len__(self) -> int:
        return len(self.pages)

    def label(self, page: int) -> str:
        return self.pages[page - 1][0]

    def text(self, page: int) -> str:
        return "\n".join("\t".join(b.cells) for b in self.pages[page - 1][1])

    def marks(self, page: int, start: int, end: int) -> list[list[int]]:
        """[block, cell, from, to] in UTF-16 units, which is how the browser counts."""
        out, at = [], 0
        for b, block in enumerate(self.pages[page - 1][1]):
            for c, cell in enumerate(block.cells):
                s, e = max(start, at), min(end, at + len(cell))
                if s < e:
                    out.append([b, c, _utf16(cell[:s - at]), _utf16(cell[:e - at])])
                at += len(cell) + 1
        return out

    def view(self, page: int) -> dict:
        return {"kind": "text", "blocks": [[b.kind, list(b.cells)] for b in self.pages[page - 1][1]]}


def _utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def split_parts(blocks: list[Block]) -> list[tuple[str, list[Block]]]:
    """Cut a document without pages into parts, preferably before a heading."""
    parts: list[list[Block]] = [[]]
    size = 0
    for block in blocks:
        length = sum(map(len, block.cells))
        if parts[-1] and (size + length > PART_CHARS or (block.kind == "heading" and size > PART_CHARS / 2)):
            parts.append([])
            size = 0
        parts[-1].append(block)
        size += length
    return [(f"part {n}" if len(parts) > 1 else "full text", part) for n, part in enumerate(parts, 1)]


def _local(node: ElementTree.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]


def office_blocks(root: ElementTree.Element) -> list[Block]:
    """Paragraphs and table rows. Word, PowerPoint and HWPX share the names p, t, tbl, tr and tc."""
    blocks: list[Block] = []

    def inline(node: ElementTree.Element, nested: list[ElementTree.Element]) -> str:
        out = []
        for child in node:
            name = _local(child)
            if name in ("tbl", "txbxContent", "p", "subList"):
                nested.append(child)
            elif name == "t":
                out.append((child.text or "") + "".join(" " + "".join(e.itertext()) + (e.tail or "") for e in child))
            elif name == "tab":
                out.append(" ")
            elif name in ("br", "cr", "lineBreak"):
                out.append("\n")
            elif name not in ("Fallback", "delText", "instrText", "pPr", "rPr", "secPr"):
                out.append(inline(child, nested))
        return "".join(out)

    def walk(node: ElementTree.Element, sink: list[Block]) -> None:
        name = _local(node)
        if name == "p":
            nested: list[ElementTree.Element] = []
            text = one_line(inline(node, nested))
            style = next((v for e in node.iter() if _local(e) == "pStyle" for v in e.attrib.values()), "")
            outline = any(_local(e) == "outlineLvl" for e in node.iter())
            title = re.match(r"(?i)heading|title", style) or outline
            if text:
                sink.append(Block("heading" if title else "text", (text,)))
            for child in nested:
                walk(child, sink)
        elif name == "tbl":
            for row in (r for r in node if _local(r) == "tr"):
                cells = []
                for cell in (c for c in row if _local(c) == "tc"):
                    inner: list[Block] = []
                    for child in cell:
                        walk(child, inner)
                    cells.append(" ".join(" ".join(b.cells) for b in inner))
                if any(cells):
                    sink.append(Block("row", tuple(cells)))
        elif name != "Fallback":
            for child in node:
                walk(child, sink)

    walk(root, blocks)
    return blocks


def _xml(archive: zipfile.ZipFile, name: str) -> ElementTree.Element:
    if archive.getinfo(name).file_size > MAX_XML:
        raise InputError(f"{name} is too large")
    return ElementTree.fromstring(archive.read(name))


def _numbered(archive: zipfile.ZipFile, pattern: str) -> list[str]:
    found = [(int(m[1]), n) for n in archive.namelist() if (m := re.fullmatch(pattern, n))]
    return [n for _, n in sorted(found)]


def read_docx(name: str, path: Path) -> Source:
    with zipfile.ZipFile(path) as z:
        blocks = office_blocks(_xml(z, "word/document.xml"))
        for notes in ("word/footnotes.xml", "word/endnotes.xml"):
            if notes in z.namelist():
                blocks += office_blocks(_xml(z, notes))
    return TextSource(name, split_parts(blocks))


def read_hwpx(name: str, path: Path) -> Source:
    with zipfile.ZipFile(path) as z:
        blocks = [b for s in _numbered(z, r"Contents/section(\d+)\.xml") for b in office_blocks(_xml(z, s))]
    return TextSource(name, split_parts(blocks))


def read_pptx(name: str, path: Path) -> Source:
    with zipfile.ZipFile(path) as z:
        targets = {r.get("Id"): r.get("Target") for r in _xml(z, "ppt/_rels/presentation.xml.rels")}
        order = [next(v for k, v in e.attrib.items() if k.endswith("}id"))
                 for e in _xml(z, "ppt/presentation.xml").iter() if _local(e) == "sldId"]
        pages = []
        for n, rel in enumerate(order, 1):
            slide = "ppt/" + targets[rel].removeprefix("/ppt/")
            blocks = office_blocks(_xml(z, slide))
            rels = re.sub(r"slides/(.+)$", r"slides/_rels/\1.rels", slide)
            for r in (_xml(z, rels) if rels in z.namelist() else ()):
                if r.get("Type", "").endswith("/notesSlide"):
                    blocks += office_blocks(_xml(z, "ppt/" + r.get("Target").removeprefix("../")))
            pages.append((f"slide {n}", blocks))
    return TextSource(name, pages)


class _Html(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "nav", "svg", "head", "iframe", "select", "button"}
    VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "source", "area", "base", "col", "embed", "track"}
    BREAK = {"p", "div", "li", "ul", "ol", "section", "article", "main", "header", "footer", "aside", "blockquote",
             "pre", "table", "tr", "caption", "figcaption", "dt", "dd", "dl", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
             "figure", "body", "details", "summary", "address"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self.buffer: list[str] = []
        self.row: list[str] | None = None
        self.in_cell = False
        self.skipping: list[str] = []
        self.heading = False

    def flush(self) -> None:
        if self.in_cell:
            self.buffer.append(" ")
            return
        text = one_line("".join(self.buffer))
        self.buffer.clear()
        if text:
            self.blocks.append(Block("heading" if self.heading else "text", (text,)))

    def end_cell(self) -> None:
        if self.in_cell and self.row is not None:
            self.row.append(one_line("".join(self.buffer)))
            self.buffer.clear()
            self.in_cell = False

    def end_row(self) -> None:
        self.end_cell()
        if self.row and any(self.row):
            self.blocks.append(Block("row", tuple(self.row)))
        self.row = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skipping:
            if tag == self.skipping[-1]:
                self.skipping.append(tag)
            return
        hidden = any(k == "hidden" or (k == "style" and re.search(r"display\s*:\s*none", v or "")) for k, v in attrs)
        if tag in self.SKIP or (hidden and tag not in self.VOID):
            self.skipping.append(tag)
        elif tag == "br":
            self.buffer.append("\n")
        elif tag == "tr":
            self.end_row()
            self.flush()
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.end_cell()
            self.in_cell = True
        elif tag in self.BREAK:
            self.flush()
            self.heading = bool(re.fullmatch(r"h[1-6]", tag))

    def handle_endtag(self, tag: str) -> None:
        if self.skipping:
            if tag == self.skipping[-1]:
                self.skipping.pop()
        elif tag in ("td", "th"):
            self.end_cell()
        elif tag in ("tr", "table"):
            self.end_row()
        elif tag in self.BREAK:
            self.flush()
            self.heading = False

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.buffer.append(data)


def decode(data: bytes) -> str:
    declared = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", data[:4096], re.IGNORECASE)
    for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else None,
                     declared and declared[1].decode(), "cp949", "cp1252"):
        try:
            if encoding:
                return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def read_html(name: str, path: Path) -> Source:
    parser = _Html()
    parser.feed(decode(path.read_bytes()))
    parser.close()
    parser.end_row()
    parser.flush()
    return TextSource(name, split_parts(parser.blocks))


def read_markdown(name: str, path: Path) -> Source:
    blocks: list[Block] = []
    row: list[str] | None = None
    kind = "text"
    for token in MarkdownIt("commonmark", {"html": False}).enable("table").parse(decode(path.read_bytes())):
        if token.type == "tr_open":
            row = []
        elif token.type == "tr_close":
            blocks.append(Block("row", tuple(row or ())))
            row = None
        elif token.type in ("heading_open", "heading_close"):
            kind = "heading" if token.type == "heading_open" else "text"
        elif token.type == "inline":
            text = plain(token)
            row.append(text) if row is not None else blocks.append(Block(kind, (text,)))
        elif token.type in ("fence", "code_block"):
            blocks += [Block("text", (line,)) for line in token.content.splitlines() if line.strip()]
    return TextSource(name, split_parts(blocks))


def plain(inline) -> str:
    """Visible text of a Markdown inline token."""
    return "".join(" " if t.type in ("softbreak", "hardbreak") else t.content
                   for t in inline.children or [] if t.type in ("text", "code_inline", "softbreak", "hardbreak"))


def read_text(name: str, path: Path) -> Source:
    paragraphs = re.split(r"\n\s*\n", decode(path.read_bytes()).replace("\r\n", "\n"))
    return TextSource(name, split_parts([Block("text", (one_line(p),)) for p in paragraphs if p.strip()]))


# ---------------------------------------------------------------- spreadsheets

class SheetSource(Source):
    """Evidence is given as cell addresses: a whole row would contain too many numbers to prove anything."""
    kind = "grid"

    def __init__(self, name: str, sheets: list[tuple[str, dict[tuple[int, int], str]]]):
        super().__init__(name)
        self.sheets = sheets

    def __len__(self) -> int:
        return len(self.sheets)

    def label(self, page: int) -> str:
        return self.sheets[page - 1][0]

    def text(self, page: int) -> str:
        rows: dict[int, list[str]] = {}
        for (r, c), value in sorted(self.sheets[page - 1][1].items()):
            rows.setdefault(r, []).append(f"{get_column_letter(c)}{r}={value}")
        return "\n".join(" | ".join(cells) for cells in rows.values())

    def cell(self, page: int, address: str) -> tuple[int, int, str] | None:
        try:
            letters, row = coordinate_from_string(address.upper().replace("$", ""))
            column = column_index_from_string(letters)
        except (ValueError, openpyxl.utils.exceptions.CellCoordinatesException):
            return None
        value = self.sheets[page - 1][1].get((row, column))
        return None if value is None else (row, column, value)

    def grid(self, page: int, cells: list[tuple[int, int]]) -> dict:
        """The cited cells with their neighbours; far-apart rows and columns are folded."""
        data = self.sheets[page - 1][1]
        max_row, max_col = max(r for r, _ in data), max(c for _, c in data)
        rows = sorted({r + d for r, _ in cells for d in (-1, 0, 1) if 1 <= r + d <= max_row})
        cols = sorted({c + d for _, c in cells for d in (-1, 0, 1) if 1 <= c + d <= max_col})
        return {"kind": "grid", "columns": [get_column_letter(c) for c in cols], "rows": rows,
                "cells": [[data.get((r, c), "") for c in cols] for r in rows],
                "marked": [[rows.index(r), cols.index(c)] for r, c in cells]}


def _cell_text(cell) -> str:
    value = cell.value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value.isoformat(" ").removesuffix(" 00:00:00") if hasattr(value, "isoformat") else one_line(str(value))
    percent = "%" in (cell.number_format or "")
    number = value * 100 if percent else value
    return f"{number:.12g}" + ("%" if percent else "") if abs(number) < 1e12 else f"{number:.0f}"


def read_xlsx(name: str, path: Path) -> Source:
    book = openpyxl.load_workbook(path, data_only=True)
    sheets = []
    for sheet in book.worksheets:
        cells = {(c.row, c.column): _cell_text(c) for row in sheet.iter_rows() for c in row if c.value is not None}
        if cells:
            sheets.append((f"sheet {sheet.title}", cells))
    return SheetSource(name, sheets)


def read_csv(name: str, path: Path) -> Source:
    text = decode(path.read_bytes())
    delimiter = "\t" if path.suffix.lower() == ".tsv" else max(",;\t", key=text[:5000].count)
    cells = {(r, c): one_line(v) for r, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), 1)
             for c, v in enumerate(row, 1) if v.strip()}
    return SheetSource(name, [("table", cells)] if cells else [])


# ---------------------------------------------------------------- loading

READERS: dict[str, Callable[[str, Path], Source]] = {
    ".pdf": PdfSource, ".docx": read_docx, ".pptx": read_pptx, ".hwpx": read_hwpx, ".xlsx": read_xlsx, ".xlsm": read_xlsx,
    ".csv": read_csv, ".tsv": read_csv, ".html": read_html, ".htm": read_html, ".md": read_markdown,
    ".markdown": read_markdown, ".txt": read_text,
}
OLD_FORMATS = {".doc": "docx", ".xls": "xlsx", ".ppt": "pptx", ".hwp": "hwpx", ".rtf": "docx", ".odt": "docx",
               ".ods": "xlsx", ".odp": "pptx", ".pages": "docx", ".numbers": "xlsx", ".key": "pptx", ".epub": "html"}


def read_source(name: str, path: Path) -> Source:
    suffix = path.suffix.lower()
    if suffix in OLD_FORMATS:
        raise InputError(f"{suffix} is not supported; save it as .{OLD_FORMATS[suffix]} or .pdf")
    if suffix not in READERS:
        raise InputError(f"{suffix or 'this file type'} is not supported")
    try:
        source = READERS[suffix](name, path)
        pages = len(source)
    except InputError:
        raise
    except Exception as error:  # a damaged or encrypted file must not stop the other files
        raise InputError(f"cannot be opened ({type(error).__name__}: {error})") from error
    if not pages or not any(source.text(p).strip() for p in range(1, pages + 1)):
        raise InputError("contains no readable text")
    return source


def load_sources(location: Path, skip: Path | None = None) -> tuple[dict[str, Source], list[dict]]:
    """Returns readable sources by name, and the files or pages that could not be read."""
    if location.is_file():
        files = {location.name: location}
    elif location.is_dir():
        files = {p.relative_to(location).as_posix(): p for p in sorted(location.rglob("*"))
                 if p.is_file() and not any(part.startswith((".", "~$")) for part in p.relative_to(location).parts)
                 and p.suffix.lower() in {**READERS, **OLD_FORMATS}
                 and not p.name.endswith(".factlight.html") and not (skip and p.resolve() == skip.resolve())}
    else:
        raise InputError(f"sources not found: {location}")
    sources, unread = {}, []
    for name, path in files.items():
        try:
            sources[name] = read_source(name, path)
        except InputError as error:
            unread.append({"source": name, "why": str(error)})
            continue
        if pages := sources[name].unreadable_pages():
            unread.append({"source": name, "pages": pages, "why": "no selectable text, probably a scan"})
    if not sources:
        detail = "; ".join(f"{u['source']}: {u['why']}" for u in unread)
        raise InputError(f"no readable source in {location}" + (f" ({detail})" if detail else ""))
    return sources, unread
