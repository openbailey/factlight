# /// script
# requires-python = ">=3.10"
# dependencies = ["pytest>=8,<10", "reportlab>=4,<5", "pypdfium2>=5,<6", "pillow>=10,<13", "markdown-it-py>=3,<5",
#   "openpyxl>=3.1,<4", "python-docx>=1.1,<2", "python-pptx>=1,<2"]
# ///
"""Run with: uv run tests/test_factlight.py"""
import base64
import io
import json
import re
import sys
from pathlib import Path

import pytest
from PIL import Image
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/factlight/scripts"))
import factlight as fl  # noqa: E402
from factlight_lib import InputError, documents, numbers, text as fltext, web  # noqa: E402
from factlight_lib.check import check_claim  # noqa: E402


def load(folder):
    return documents.load_sources(folder)[0]


@pytest.fixture
def sources(tmp_path):
    folder = tmp_path / "sources"
    folder.mkdir()
    pdf = canvas.Canvas(str(folder / "annual.pdf"), pagesize=(600, 800))
    pdf.drawString(60, 700, "Revenue increased 13% to $4,217 million in 2023.")
    pdf.drawString(60, 680, "Prior-year revenue was $3,732 million.")
    pdf.drawString(60, 660, "Thirty-four percent of customers renewed, up 2 percentage points.")
    pdf.showPage()
    pdf.drawString(60, 700, "The board has nine members.")
    pdf.showPage()
    pdf.save()
    return folder


def check(sources, text, quote, verdict="supported", page=1, **extra):
    claim = {"id": 1, "text": text, "verdict": verdict,
             "evidence": [{"source": "annual.pdf", "page": page, "quote": quote}], **extra}
    return check_claim(claim, load(sources))


REVENUE = "Revenue increased 13% to $4,217 million in 2023"


@pytest.mark.parametrize("text", [
    "Revenue grew 13% in 2023", "Revenue reached $4.2 billion", "Revenue was $4,217 million", "Revenue was $4.217bn"])
def test_correct_and_rounded_numbers_stay_supported(sources, text):
    assert check(sources, text, REVENUE)["verdict"] == "supported"


@pytest.mark.parametrize("text", [
    "Revenue grew 18%", "Revenue reached $4.3 billion", "Revenue was $4.2 million", "Revenue grew 13% in 2022",
    "Revenue grew 3%", "Revenue rose 13 percentage points", "Revenue grew eighteen percent"])
def test_wrong_numbers_are_lowered(sources, text):
    result = check(sources, text, REVENUE)
    assert result["verdict"] == "unconfirmed" and result["notes"]


def test_spelled_out_source_numbers(sources):
    quote = "Thirty-four percent of customers renewed, up 2 percentage points"
    assert check(sources, "34% of customers renewed", quote)["verdict"] == "supported"
    assert check(sources, "Renewals rose 2 percentage points", quote)["verdict"] == "supported"
    assert check(sources, "Renewals rose 2%", quote)["verdict"] == "unconfirmed"


@pytest.mark.parametrize("text, quote, ok", [
    ("rose by 0.20 m", "increased by 0.20 [0.15 to 0.25] m", True),
    ("rose by 0.30 m", "increased by 0.20 [0.15 to 0.25] m", False),
    ("a 9mm gap", "a 4mm gap", False),
    ("36 million pairs", "36M sentences", True),
    ("113,000 examples", "113k examples", True),
    ("worth $5m", "worth $5 million", True),
    ("nine workshops", "three workshops", False),
    ("3 workshops", "three workshops", True),
    ("one of the workshops", "a workshop", True)])
def test_units_and_number_words(text, quote, ok):
    missing, _ = numbers.missing_numbers(text, [quote], None)
    assert (missing == []) is ok


def test_calc_result_must_match_number_words():
    quotes = ["340M parameters", "110M parameters"]
    assert numbers.missing_numbers("about three times as many", quotes, "340 / 110") == ([], None)
    assert numbers.missing_numbers("about five times as many", quotes, "340 / 110") == (["five"], None)


def test_blank_pages_are_not_reported_as_scans(tmp_path, capsys):
    pdf = canvas.Canvas(str(tmp_path / "x.pdf"))
    pdf.drawString(60, 700, "Text")
    pdf.showPage()
    pdf.showPage()
    pdf.rect(100, 100, 300, 300, fill=1)  # ink without text, like a scan
    pdf.showPage()
    pdf.save()
    assert fl.main(["extract", str(tmp_path / "x.pdf"), "-o", str(tmp_path / "out")]) == 0
    assert json.loads(capsys.readouterr().out)["unread"][0]["pages"] == [3]


def test_invented_quote_is_lowered(sources):
    assert check(sources, "Revenue doubled", "Revenue doubled in the year")["verdict"] == "unconfirmed"
    assert check(sources, "Revenue fell", "Revenue fell sharply", "contradicted")["verdict"] == "unconfirmed"


def test_wrong_page_names_the_right_one(sources):
    result = check(sources, "The board has 9 members", "The board has nine members", page=1)
    assert result["verdict"] == "unconfirmed" and "page 2" in result["notes"][0]


def test_quote_may_not_start_inside_a_number(sources):
    assert check(sources, "It was 3%", "3% to $4,217 million")["verdict"] == "unconfirmed"
    assert check(sources, "It was 217 million", "217 million in 2023")["verdict"] == "unconfirmed"


def test_one_bad_quote_is_enough_to_lower(sources):
    result = check_claim({"id": 1, "text": "Revenue grew 13%", "verdict": "supported", "evidence": [
        {"source": "annual.pdf", "page": 1, "quote": REVENUE},
        {"source": "annual.pdf", "page": 1, "quote": "this text was made up"}]}, load(sources))
    assert result["verdict"] == "unconfirmed"


def test_calc(sources):
    evidence = [{"source": "annual.pdf", "page": 1, "quote": q}
                for q in (REVENUE, "Prior-year revenue was $3,732 million")]
    base = {"id": 1, "text": "Revenue rose by $485 million", "verdict": "supported", "evidence": evidence}
    loaded = load(sources)
    assert check_claim({**base, "calc": "4217000000 - 3732000000"}, loaded)["verdict"] == "supported"
    assert check_claim({**base, "calc": "485000000 + 0 * 4217000000"}, loaded)["verdict"] == "unconfirmed"
    assert numbers.missing_numbers("7 times", ["3.5 days", "12 hours"], "3.5 * 24 / 12") == ([], None)
    with pytest.raises(InputError):
        numbers.calculate("__import__('os').system('true')")


def test_correction_needs_evidence(sources):
    assert check(sources, "Revenue grew 18%", REVENUE, "contradicted", correction="13%")["correction"] == "13%"
    assert check(sources, "Revenue grew 18%", REVENUE, "contradicted", correction="14%")["correction"] is None


def test_matching_ignores_typography_but_not_signs():
    assert fltext.find_all("state-of-the-art “model”", "the state-of-\r\nthe-art \"model\" is")
    assert fltext.find_all("recommendation", "recommenda￾\r\ntion")
    assert not fltext.find_all("change of 5 points", "change of -5 points")


def test_footnote_marks_do_not_join_numbers(tmp_path):
    pdf = canvas.Canvas(str(tmp_path / "f.pdf"), pagesize=(600, 800))
    line = pdf.beginText(60, 700)
    line.setFont("Helvetica", 12)
    line.textOut("Warming since 1900")
    line.setFont("Helvetica", 7)
    line.setRise(5)
    line.textOut("6")
    line.setFont("Helvetica", 12)
    line.setRise(0)
    line.textOut(" was 1.1 degrees in 2020.")
    pdf.drawText(line)
    pdf.save()
    source = load(tmp_path / "f.pdf")["f.pdf"]
    assert "1900 6" in source.text(1)
    (start, end), = fltext.find_all("Warming since 1900", source.text(1))
    assert len(source.marks(1, start, end)) == 1
    assert fltext.find_all("since 1900 6 was 1.1 degrees in 2020", source.text(1))


def test_highlight_sits_on_the_quoted_line(sources):
    source = load(sources)["annual.pdf"]
    (start, end), = fltext.find_all("Prior-year revenue", source.text(1))
    (left, top, width, height), = source.marks(1, start, end)
    assert left == pytest.approx(10, abs=0.3)  # x = 60 of 600
    assert top < (800 - 680) / 8 < top + height  # baseline y = 680 of 800
    assert 10 < width < 25


def build(tmp_path, sources, report, claims):
    (tmp_path / "r.md").write_text(report, "utf-8")
    (tmp_path / "c.json").write_text(json.dumps(claims), "utf-8")
    out = tmp_path / "out.html"
    code = fl.main(["build", str(tmp_path / "r.md"), "--sources", str(sources),
                    "--claims", str(tmp_path / "c.json"), "-o", str(out)])
    return code, out


def test_build_marks_claims_across_formatting_and_lists_gaps(tmp_path, sources, capsys):
    report = "# Review\n\nRevenue **grew 13%** in 2023. The team has 40 people.\n"
    code, out = build(tmp_path, sources, report, [{
        "text": "Revenue **grew 13%** in 2023", "verdict": "supported",
        "evidence": [{"source": "annual.pdf", "page": 1, "quote": REVENUE}]}])
    summary = json.loads(capsys.readouterr().out)
    page = out.read_text("utf-8")
    assert code == 0 and summary["counts"]["supported"] == 1
    assert len(re.findall('<span class="claim supported" data-claim="1">', page)) == 3
    assert summary["unchecked_number_sentences"] == [{"sentence": "The team has 40 people.", "numbers": ["40"]}]


def test_untrusted_text_cannot_inject_markup(tmp_path, sources):
    attack = "</script><script>alert(1)</script>"
    report = f"# {attack}\n\nRevenue grew. {attack} [x](javascript:alert(1)) ![p](https://example.com/p.png) {{{{DATA}}}}\n"
    code, out = build(tmp_path, sources, report, [{"text": "Revenue grew", "verdict": "no_source", "reason": attack}])
    page = out.read_text("utf-8")
    assert code == 0
    assert "<script>alert" not in page and 'href="javascript' not in page and "<img src=\"https" not in page
    assert page.count('"claims":') == 1


def test_claim_missing_from_report_is_an_error(tmp_path, sources, capsys):
    code, out = build(tmp_path, sources, "# R\n\nText.\n", [{"text": "Not there", "verdict": "no_source"}])
    assert code == 2 and not out.exists() and "Not there" in capsys.readouterr().err


# ---------------------------------------------------------------- number notations

@pytest.mark.parametrize("text, quote, ok", [
    # Korean
    ("매출은13% 증가", "매출은 18% 증가", False),
    ("매출 5조원", "매출 4조원", False),
    ("2조 2,506억 원", "예산 2조 2,506억원", True),
    ("약 2.3조 원", "예산 2조 2,506억원", True),
    ("2조 2천억여 원", "2조 2,506억원", True),
    ("3만 5천 명", "35,000명", True),
    ("3천만 명", "30,000,000명", True),
    ("3천만 명", "300만 명", False),
    ("34퍼센트", "34%", True),
    ("2%포인트 상승", "2%p 상승", True),
    ("2% 상승", "2%p 상승", False),
    ("4억 원", "(단위: 백만원) 400", True),
    ("2026\ub144 10\uc6d4", "(\u201926\ub144 10\uc6d4)", True), ("2025\ub144", "\u201926\ub144", False),
    # European and other separators
    ("13,5 %", "13,9 %", False), ("13,5 %", "13.5%", True), ("1.234,5 Mio", "1,234.5 million", True),
    ("1.234,5", "1.234,9", False), ("1\u202f234 people", "1,234 people", True), ("1.234.567", "1,234,567", True),
    # ranges, names and table scales
    ("34-45% of it", "34\u201345% of it", True), ("34-45% of it", "34\u201342% of it", False),
    ("COVID-19 fell 5%", "it fell 5%", True), ("mid-2023", "mid-2022", False),
    ("$4.2 billion", "(in millions) 4,217", True), ("25 basis points", "0.25 percentage points", True),
    ("five million", "5,000,000", True), ("two hundred", "200", True),
    # hedges
    ("more than 2,000 sites", "2,345 sites", True), ("more than 2,000 sites", "1,945 sites", False),
    ("about 4,000 sites", "4,217 sites", True), ("4,000 sites", "4,217 sites", False),
    ("nearly 80%", "78%", True), ("nearly 80%", "62%", False)])
def test_notations(text, quote, ok):
    missing, problem = numbers.missing_numbers(text, [quote], None)
    assert problem is None and (missing == []) is ok, missing


# ---------------------------------------------------------------- formats

@pytest.fixture
def mixed(tmp_path):
    import docx
    import openpyxl
    import pptx
    folder = tmp_path / "mixed"
    folder.mkdir()
    doc = docx.Document()
    doc.add_heading("Plan", 1)
    doc.add_paragraph("The budget is \U0001f4b0 $12 million for 2024.")
    table = doc.add_table(rows=2, cols=2)
    for cell, value in zip([c for row in table.rows for c in row.cells], ["Team", "People", "Research", "48"]):
        cell.text = value
    doc.save(folder / "plan.docx")
    deck = pptx.Presentation()
    for title in ("Opening", "Sales rose 9% in spring"):
        deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = title
    deck.save(folder / "deck.pptx")
    book = openpyxl.Workbook()
    book.active.title = "GDP"
    for row in (["Country", 2021, 2022], ["Peru", 1500.25, 0.134], ["Chile", 1700, 0.2]):
        book.active.append(row)
    book.active["C2"].number_format = "0.0%"
    book.save(folder / "data.xlsx")
    (folder / "page.html").write_text(
        "<title>x</title><script>var a = 99</script><h1>News</h1><p>Output fell&nbsp;by <b>7%</b> in May.<p hidden>secret 5%</p>"
        "<table><tr><th>City<th>Rain<tr><td>Oslo<td>763 mm</table>", "utf-8")
    (folder / "notes.md").write_text("# Notes\n\nStaff **grew** to 310.\n", "utf-8")
    (folder / "old.doc").write_bytes(b"x")
    (folder / "broken.pdf").write_bytes(b"not a pdf")
    return folder


def verdict(folder, text, **evidence):
    claim = {"id": 1, "text": text, "verdict": "supported", "evidence": [evidence]}
    return check_claim(claim, load(folder))


def test_every_format_can_prove_and_refuse(mixed):
    ok = lambda *a, **k: verdict(mixed, *a, **k)["verdict"] == "supported"
    assert ok("It costs $12 million", source="plan.docx", page=1, quote="budget is \U0001f4b0 $12 million")
    assert ok("Research has 48 people", source="plan.docx", page=1, quote="Research 48")
    assert ok("Sales rose 9%", source="deck.pptx", page=2, quote="Sales rose 9% in spring")
    assert not ok("Sales rose 9%", source="deck.pptx", page=1, quote="Sales rose 9% in spring")
    assert ok("Output fell 7%", source="page.html", page=1, quote="Output fell by 7% in May")
    assert ok("Oslo gets 763 mm", source="page.html", page=1, quote="Oslo 763 mm")
    assert not ok("It is 5%", source="page.html", page=1, quote="secret 5% here")
    assert ok("Staff grew to 310", source="notes.md", page=1, quote="Staff grew to 310")


def test_spreadsheet_cells(mixed):
    good = verdict(mixed, "Peru grew 13.4% in 2022", source="data.xlsx", page=1, cells=["A2", "C2", "C1"])
    assert good["verdict"] == "supported" and good["evidence"][0]["grid"]["marked"]
    assert verdict(mixed, "Peru grew 20% in 2022", source="data.xlsx", page=1, cells=["A2", "C2", "C1"])["verdict"] == "unconfirmed"
    assert "No value" in verdict(mixed, "x", source="data.xlsx", page=1, cells=["Z99"])["notes"][0]
    assert "give 'cells'" in verdict(mixed, "x", source="data.xlsx", page=1, quote="Peru 1500.25")["notes"][0]


def test_unreadable_files_are_listed_not_fatal(mixed):
    sources, unread = documents.load_sources(mixed)
    assert {u["source"] for u in unread} == {"old.doc", "broken.pdf"} and len(sources) == 5
    assert "docx" in next(u["why"] for u in unread if u["source"] == "old.doc")


def test_marks_count_like_the_browser(mixed):
    source = load(mixed)["plan.docx"]
    (start, end), = fltext.find_all("$12 million", source.text(1))
    (block, cell, a, b), = source.marks(1, start, end)
    shown = source.view(1)["blocks"][block][1][cell].encode("utf-16-le")
    assert shown[a * 2:b * 2].decode("utf-16-le") == "$12 million"


def test_conflicting_sources_are_kept_visible(sources):
    claim = {"id": 1, "text": "Revenue grew 13%", "verdict": "supported", "evidence": [
        {"source": "annual.pdf", "page": 1, "quote": REVENUE},
        {"source": "annual.pdf", "page": 1, "quote": "Prior-year revenue was", "against": True}]}
    assert check_claim(claim, load(sources))["conflict"]
    claim["text"] = "Revenue was $3,732 million"
    claim["evidence"][1]["quote"] = "Prior-year revenue was $3,732 million"
    assert check_claim(claim, load(sources))["verdict"] == "unconfirmed"  # opposing evidence proves nothing


def test_word_report_and_korean_page(tmp_path, sources, capsys):
    import docx
    doc = docx.Document()
    doc.add_heading("검토 *요약*", 1)
    doc.add_paragraph("1. 매출은 [2023년] 13% 증가했다. 직원은 40명이다.")
    doc.save(tmp_path / "r.docx")
    (tmp_path / "c.json").write_text(json.dumps([{
        "text": "매출은 [2023년] 13% 증가했다", "verdict": "supported",
        "evidence": [{"source": "annual.pdf", "page": 1, "quote": REVENUE}]}]), "utf-8")
    out = tmp_path / "o.html"
    assert fl.main(["build", str(tmp_path / "r.docx"), "--sources", str(sources), "--claims", str(tmp_path / "c.json"), "-o", str(out)]) == 0
    summary, page = json.loads(capsys.readouterr().out), out.read_text("utf-8")
    assert summary["counts"]["supported"] == 1 and len(summary["unchecked_number_sentences"]) == 1
    assert '<html lang="ko">' in page and "검토 *요약*" in page


@pytest.mark.parametrize("text, quote, extra, ok", [
    ("12,000 more people", "610\u00a0000 in 2024 compared to 598\u00a0000", {"calcs": "610000 - 598000"}, True),
    ("12,000 more people", "610 000 in 2024 compared to 598 000", {"calcs": "610000 - 598000"}, True),
    ("129 per 100,000", "10.6 million of 8.2 billion", {"calcs": "10600000 / 8200000000 * 100000"}, True),
    ("129 per 1,000", "10.6 million of 8.2 billion", {"calcs": "10600000 / 8200000000 * 100000"}, False),
    ("5 per 100,000", "5 per 1,000", {}, False),
    ("six countries", "Brazil, Peru", {}, False), ("two countries", "Brazil, Peru", {"count": 2}, True),
    ("up 24 points or 133%", "18 then 42", {"calcs": ["42 - 18", "(42 - 18) / 18 * 100"]}, True),
    ("2024\ub144\uacfc 2026\ub144", "(\u201824.\uc0c1\ubc18\uae30) (\u201926.\uc0c1\ubc18\uae30)", {}, True),
    ("2026\ub144 9\uc6d4", "\u201826.9. \uae30\uc900", {}, True), ("2026\ub144 8\uc6d4", "\u201826.9. \uae30\uc900", {}, False),
    ("2026\ub144 9\uc6d4 3\uc77c", "2026. 9. 3.", {}, True),
    ("1\uc778\ub2f9 30\ub9cc \uc6d0", "\uc778\ub2f9 \uc9c0\ucd9c\uc561 30\ub9cc \uc6d0", {}, True)])
def test_cases_from_the_hard_evaluation(text, quote, extra, ok):
    missing, problem = numbers.missing_numbers(text, [quote], **extra)
    assert (not missing and not problem) is ok, (missing, problem)


@pytest.mark.parametrize("text, quote, calc, ok", [
    ("about three quarters of them", "2,500M of 3,300M", "2500 / 3300", True),
    ("two thirds of them", "2,500M of 3,300M", "2500 / 3300", False),
    ("fewer than one in five did", "only 18 percent did", None, True), ("fewer than one in five did", "23 percent did", None, False),
    ("nearly three in ten had none", "29%", None, True), ("nearly three in ten had none", "41%", None, False),
    ("within three tenths of a point", "only 0.3 behind", None, True),
    ("went up by a fifth", "from 1,000 to 1,200", "(1200 - 1000) / 1000", True),
    ("went up by a third", "from 1,000 to 1,200", "(1200 - 1000) / 1000", False),
    ("a quarter of adults", "24% of adults", None, True), ("a quarter of adults", "41% of adults", None, False),
    ("more than half of them", "57 percent", None, True), ("more than half of them", "43 percent", None, False),
    ("the first half of 2024", "in spring 2024", None, True), ("a third model", "another model", None, True),
    ("3\ubd84\uc758 1", "33%", None, True), ("10\uba85 \uc911 3\uba85", "45%", None, False),
    ("$9.3 billion", "between $9.3 and $10.9 billion", None, True), ("$9.3 million", "between $9.3 and $10.9 billion", None, False),
    ("in 2023 and 5 million", "2023: 5 million", None, True),
    ("rose 4 points", "up 4 percentage points", None, True), ("rose 4%", "up 4 percentage points", None, False)])
def test_fractions_ranges_and_points(text, quote, calc, ok):
    missing, problem = numbers.missing_numbers(text, [quote], calc)
    assert (not missing and not problem) is ok, (missing, problem)


def test_search(sources, mixed, capsys):
    def run(folder, *queries):
        assert fl.main(["search", str(folder), *queries]) == 0
        return json.loads(capsys.readouterr().out)
    assert run(sources, "34%")["34%"]["hits"][0]["page"] == 1  # written as "Thirty-four percent"
    found = run(sources, "$4.2 billion", "million in 2023. Prior-year")
    assert all(f["total"] == 1 for f in found.values())  # rounded, and across a line break
    assert {h["cell"] for h in run(mixed, "peru")["peru"]["hits"]} == {"A2"}


def test_count_needs_every_item_in_the_evidence(sources):
    quote = "Thirty-four percent of customers renewed"
    good = check(sources, "Two things are named", quote, count=["customers", "percent"])
    assert good["verdict"] == "supported"
    assert check(sources, "Two things are named", quote, count=["customers", "Customers"])["verdict"] == "unconfirmed"
    assert "Counted but not" in check(sources, "Two things are named", quote, count=["customers", "dragons"])["notes"][0]


def test_page_images_keep_their_colors(tmp_path):
    pdf = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(600, 800))
    pdf.drawString(60, 750, "Three colors")
    colors = [(200, 30, 40), (20, 70, 190), (245, 240, 225)]
    for k, color in enumerate(colors):
        pdf.setFillColorRGB(*(c / 255 for c in color))
        pdf.rect(100, 100 + 200 * k, 100, 100, stroke=0, fill=1)
    pdf.save()
    view = load(tmp_path)["a.pdf"].view(1)
    picture = Image.open(io.BytesIO(base64.b64decode(view["src"].split(",")[1]))).convert("RGB")
    assert picture.size == (view["width"], view["height"]) == (1200, 1600)
    for k, color in enumerate(colors):
        seen = picture.getpixel((300, 1600 - 2 * (150 + 200 * k)))
        assert all(abs(a - b) <= 9 for a, b in zip(seen, color))


@pytest.mark.parametrize("inherited", [False, True])
def test_marks_fit_pages_that_inherit_their_size(tmp_path, inherited):
    size = "/MediaBox [0 0 400 1000]"
    stream = "BT /F1 20 Tf 100 500 Td (Revenue rose) Tj ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [3 0 R] /Count 1 {size if inherited else ''} >>",
               f"<< /Type /Page /Parent 2 0 R {'' if inherited else size} /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    body = "%PDF-1.4\n" + "".join(f"{n} 0 obj\n{o}\nendobj\n" for n, o in enumerate(objects, 1))
    (tmp_path / "a.pdf").write_bytes((body + "trailer\n<< /Root 1 0 R /Size 6 >>\n%%EOF\n").encode())
    source = load(tmp_path)["a.pdf"]
    [[left, top, _, height]] = source.marks(1, 0, len("Revenue rose"))
    assert left == pytest.approx(25, abs=1)
    assert top < 50 < top + height


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_marks_cover_the_text_on_cropped_and_rotated_pages(tmp_path, angle):
    pdf = canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(600, 800))
    pdf.setCropBox((50, 100, 550, 700))
    pdf.setPageRotation(angle)
    pdf.drawString(120, 400, "Revenue rose")
    pdf.save()
    source = load(tmp_path)["a.pdf"]
    view, boxes = source.view(1), source.marks(1, 0, len("Revenue rose"))
    picture = Image.open(io.BytesIO(base64.b64decode(view["src"].split(",")[1]))).convert("L")
    ink = picture.point(lambda v: 255 if v < 128 else 0).getbbox()
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, bottom = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    marked = [left * picture.width / 100, top * picture.height / 100, right * picture.width / 100, bottom * picture.height / 100]
    assert all(abs(a - b) < 14 for a, b in zip(ink, marked))


def test_addresses_are_read_from_markdown_and_word(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("See [the paper](https://example.org/a_(b).pdf). Also https://example.org/x?y=1&amp;z=2, "
                      "<https://example.org/x?y=1&z=2#part> and (https://example.org/last).", "utf-8")
    assert web.urls_in(report) == ["https://example.org/a_(b).pdf", "https://example.org/x?y=1&z=2", "https://example.org/last"]
    import docx
    document = docx.Document()
    paragraph = document.add_paragraph("Growth was 13% (source: https://example.org/in-text).")
    paragraph.part.relate_to("https://example.org/linked", docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    document.save(str(tmp_path / "report.docx"))
    assert set(web.urls_in(tmp_path / "report.docx")) == {"https://example.org/linked", "https://example.org/in-text"}


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/x", "http://localhost/x", "http://169.254.169.254/latest/meta-data",
                                 "http://10.0.0.8/", "http://[::1]/", "file:///etc/passwd", "ftp://example.org/a"])
def test_private_addresses_are_never_fetched(tmp_path, url):
    result = web.fetch([url], tmp_path / "sources")
    assert not result["saved"] and len(result["failed"]) <= 1
    assert not [p for p in (tmp_path / "sources").iterdir() if p.name != web.INDEX]


def test_fetched_pages_become_sources_with_a_link(tmp_path, monkeypatch, capsys):
    pages = {
        "https://example.org/report?id=7": (b"<html><body><h1>Annual report</h1><p>Revenue increased 13% to $4,217 million.</p></body></html>",
                                            "text/html", "utf-8"),
        "https://www.example.org/data.pdf": (b"not a pdf", "application/zip", ""),
    }

    def get(url):
        if url not in pages:
            raise web._Refused("the site answered 403 Forbidden")
        return pages[url]

    monkeypatch.setattr(web, "_get", get)
    report = tmp_path / "report.md"
    report.write_text("Revenue grew 18% ([report](https://example.org/report?id=7)) [1]. More: https://www.example.org/data.pdf "
                      "and https://example.org/blocked [2, 3].\n\n1. https://example.org/report?id=7", "utf-8")
    folder = tmp_path / "sources"
    assert fl.main(["fetch", "--report", str(report), "-o", str(folder)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["saved"] == [{"url": "https://example.org/report?id=7", "source": "example.org-report-id-7.html"}]
    assert {f["url"]: f["why"] for f in result["failed"]} == {
        "https://www.example.org/data.pdf": "application/zip cannot be read",
        "https://example.org/blocked": "the site answered 403 Forbidden"}
    monkeypatch.setattr(web, "_get", lambda url: pytest.fail("a page that is already there must not be downloaded again"))
    pages.clear()
    again = web.fetch(["https://example.org/report?id=7"], folder)
    assert again["saved"] == result["saved"] and not again["failed"]

    claims = tmp_path / "claims.json"
    claims.write_text(json.dumps([{"text": "Revenue grew 18%", "verdict": "contradicted", "correction": "13%", "reason": "r",
                                   "evidence": [{"source": "example.org-report-id-7.html", "page": 1,
                                                 "quote": "Revenue increased 13% to $4,217 million"}]}]), "utf-8")
    out = tmp_path / "out.html"
    assert fl.main(["build", str(report), "--sources", str(folder), "--claims", str(claims), "-o", str(out),
                    "--social-image", "https://example.org/card.png"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["contradicted"] == 1
    page = out.read_text("utf-8")
    data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1])
    assert data["links"] == {"example.org-report-id-7.html": "https://example.org/report?id=7"}
    assert {u["source"]: u["why"] for u in data["unread"]} == {
        "https://www.example.org/data.pdf": "not downloaded: application/zip cannot be read",
        "https://example.org/blocked": "not downloaded: the site answered 403 Forbidden"}
    assert not data["unchecked"]  # the addresses and "[1]" marks are not facts
    assert '<meta property="og:image" content="https://example.org/card.png">' in page
    assert '<meta name="description" content="1 contradicted.' in page


def test_names_of_fetched_files_are_safe_and_unique():
    taken: set[str] = set()
    first = web._name("https://www.example.org/a/../../etc/passwd?x=<script>", ".html", taken)
    assert re.fullmatch(r"[\w.-]+\.html", first) and ".." not in first and not first.startswith(".")
    assert web._name("https://www.example.org/a/../../etc/passwd?x=<script>", ".html", taken) != first
    assert web._name("https://example.org/paper.pdf", ".pdf", taken) == "example.org-paper.pdf"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"]))
