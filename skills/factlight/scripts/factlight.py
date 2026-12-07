# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdfium2>=5,<6", "pillow>=10,<13", "markdown-it-py>=3,<5", "openpyxl>=3.1,<4"]
# ///
"""Factlight: check a report against its sources and show the evidence in the original.

  uv run factlight.py extract SOURCES -o WORKDIR [--report REPORT]
  uv run factlight.py search SOURCES "words or a number" ["more words"]
  uv run factlight.py build REPORT --sources SOURCES --claims claims.json -o report.factlight.html

Sources: pdf, docx, pptx, xlsx, csv, html, md, txt, hwpx. Reports: md, txt, docx, pptx, html, hwpx.

The agent proposes verdicts. This script can only lower them: a quote that is not in the source,
or a number that is not in the evidence, turns "supported" into "unconfirmed".
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

from factlight_lib import InputError
from factlight_lib.check import RESULTS, check_claim, load_claims
from factlight_lib.documents import load_sources
from factlight_lib.report import language_of, read_report, render_report, title_of
from factlight_lib.search import search
from factlight_lib.text import visible

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "report.html"


def cmd_extract(args: argparse.Namespace) -> dict:
    sources, unread = load_sources(args.sources, skip=args.report)
    args.output.mkdir(parents=True, exist_ok=True)
    summary = []
    for name, source in sources.items():
        target = args.output / (name.replace("/", "__") + ".txt")
        target.write_text("\n\n".join(
            f"=== {name} | page {n}" + ("" if source.kind == "image" else f" ({source.label(n)})") + " ===\n"
            + visible(source.text(n)).replace("\r\n", "\n") for n in range(1, len(source) + 1)), "utf-8")
        summary.append({"source": name, "pages": len(source), "evidence": "cells" if source.kind == "grid" else "quote",
                        "text": str(target)})
    result = {"sources": summary, "unread": unread}
    if args.report:
        target = args.output / "_report.md"
        target.write_text(read_report(args.report), "utf-8")
        result["report"] = str(target)
    return result


def cmd_search(args: argparse.Namespace) -> dict:
    sources, _ = load_sources(args.sources)
    return {query: search(sources, query, args.limit) for query in args.queries}


def cmd_build(args: argparse.Namespace) -> dict:
    markdown = read_report(args.report)
    sources, unread = load_sources(args.sources, skip=args.report)
    results = [check_claim(claim, sources) for claim in load_claims(args.claims)]
    body, lost, unchecked = render_report(markdown, results)
    if lost:
        raise InputError("claim text must be copied exactly from one paragraph, list item or table cell of the "
                         "report, and claims must not overlap. Not found: " + json.dumps(lost, ensure_ascii=False))
    views: dict[str, dict] = {}
    for result in results:
        for n, item in enumerate(result["evidence"]):
            item.pop("quotes")
            grid = item.pop("grid", None)
            item["view"] = f"{result['id']}.{n}" if grid else f"{item['source']}#{item['page']}"
            if item["view"] not in views:
                views[item["view"]] = grid or sources[item["source"]].view(item["page"])
    data = {"claims": results, "views": views, "unchecked": unchecked, "sources": list(sources), "unread": unread}
    parts = {"{{TITLE}}": html.escape(title_of(markdown, args.report.stem)), "{{LANG}}": args.lang or language_of(markdown),
             "{{REPORT}}": body, "{{DATA}}": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")}
    page = re.sub("|".join(map(re.escape, parts)), lambda m: parts[m.group()], TEMPLATE.read_text("utf-8"))
    args.output.write_text(page, "utf-8")
    return {
        "output": str(args.output),
        "counts": {v: sum(r["verdict"] == v for r in results) for v in RESULTS},
        "downgraded": [{"id": r["id"], "text": r["text"], "from": r["proposed"], "why": r["notes"]}
                       for r in results if r["verdict"] != r["proposed"]],
        "notes": [{"id": r["id"], "notes": r["notes"]} for r in results if r["notes"] and r["verdict"] == r["proposed"]],
        "unchecked_number_sentences": unchecked,
        "unread": unread,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factlight", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract", help="write the text of every source, and of the report if given")
    extract.add_argument("sources", type=Path)
    extract.add_argument("-o", "--output", type=Path, required=True)
    extract.add_argument("--report", type=Path)
    extract.set_defaults(run=cmd_extract)
    find = commands.add_parser("search", help="find words across line breaks, or a number in any notation")
    find.add_argument("sources", type=Path)
    find.add_argument("queries", nargs="+", metavar="QUERY")
    find.add_argument("--limit", type=int, default=12, help="hits per query (default 12)")
    find.set_defaults(run=cmd_search)
    build = commands.add_parser("build", help="verify claims and write the HTML report")
    build.add_argument("report", type=Path)
    build.add_argument("--sources", type=Path, required=True)
    build.add_argument("--claims", type=Path, required=True)
    build.add_argument("-o", "--output", type=Path, required=True)
    build.add_argument("--lang", choices=("en", "ko"), help="language of the page (default: that of the report)")
    build.set_defaults(run=cmd_build)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(args.run(args), ensure_ascii=False, indent=2))
        return 0
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
