# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1,<4"]
# ///
"""Blind evaluation of the skill.

  uv run evals/run.py prepare DIR [CASE...]   # download sources, write the reports without the answers
  uv run evals/run.py score DIR [CASE...]     # compare DIR/CASE/report.factlight.html with the answer key

Between the two, let an agent that cannot see evals/ run the skill in each case folder.
Web pages change over time, so some answers may no longer fit their live sources.
"""
import csv
import io
import json
import re
import sys
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

import openpyxl

CASES = Path(__file__).parent / "cases"
EXPECTED = {"true": "supported", "wrong": "contradicted", "unsourced": "no_source"}
VERDICTS = ("contradicted", "unconfirmed", "no_source", "supported")  # a sentence gets its worst claim


def number(text: str) -> float | str:
    try:
        return float(text)
    except ValueError:
        return text


def download(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; factlight-eval)"})
    with urllib.request.urlopen(request, timeout=180) as response:
        data = response.read()
    if "worldbank" in url:  # a zip with the table and its metadata
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            data = z.read(next(n for n in z.namelist() if n.startswith("API_")))
    if target.suffix == ".xlsx":
        book = openpyxl.Workbook()
        book.active.title = "Population"
        for row in csv.reader(io.StringIO(data.decode("utf-8-sig"))):
            values = row[:4] + [number(v) for v in row[4:]] if row[:1] != ["Country Name"] else row
            book.active.append(values)
        book.save(target)
    else:
        target.write_bytes(data)


def prepare(root: Path, names: list[str]) -> None:
    for name in names:
        case = json.loads((CASES / name / "key.json").read_text("utf-8"))
        (root / name / "sources").mkdir(parents=True, exist_ok=True)
        for file, url in case["sources"].items():
            target = root / name / "sources" / file
            if not target.exists():
                print(f"{name}: {file}")
                download(url, target)
        (root / name / "report.md").write_text((CASES / name / "report.md").read_text("utf-8"), "utf-8")


def squash(text: str) -> str:
    return re.sub(r"[\s*_`\\]", "", text).strip(".。")


def worst(claims: list[dict], field: str) -> str:
    return next((v for v in VERDICTS if v in {c[field] for c in claims}), "not_checked")


def score(root: Path, names: list[str]) -> None:
    final, alone, unexpected = Counter(), Counter(), []
    for name in names:
        page = (root / name / "report.factlight.html").read_text("utf-8")
        claims = json.loads(re.search(r'id="data">(.*?)</script>', page, re.S)[1])["claims"]
        for n, item in enumerate(json.loads((CASES / name / "key.json").read_text("utf-8"))["sentences"], 1):
            own = [c for c in claims if squash(c["text"]) in squash(item["text"])]
            verdict, proposed = worst(own, "verdict"), worst(own, "proposed")
            final[item["label"], verdict] += 1
            alone[item["label"], proposed] += 1
            if verdict != EXPECTED[item["label"]]:
                notes = " ".join(t for c in own for t in c["notes"])
                unexpected.append(f"{name} #{n} {item['label']} -> {verdict} (agent: {proposed}): {item['text']} {notes}")
    for title, table in (("Result", final), ("Agent alone, before the code checks", alone)):
        print(f"\n{title}\n{'':10}" + "".join(f"{v:>14}" for v in (*VERDICTS, "not_checked")))
        for label in EXPECTED:
            print(f"{label:10}" + "".join(f"{table[label, v]:>14}" for v in (*VERDICTS, "not_checked")))
    print("\nNot as expected:\n" + ("\n".join(unexpected) or "none"))


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("prepare", "score"):
        sys.exit(__doc__)
    chosen = sys.argv[3:] or sorted(p.name for p in CASES.iterdir() if p.is_dir())
    {"prepare": prepare, "score": score}[sys.argv[1]](Path(sys.argv[2]), chosen)
