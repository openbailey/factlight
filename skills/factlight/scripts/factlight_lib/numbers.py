"""Read numbers in many notations and decide whether a claimed number matches a source."""

from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass, replace

from . import InputError

CONVERSIONS = {24, 60, 365, *(10.0 ** n for n in range(13))}  # calc may use these without evidence

_SCALES = {
    "hundred": 1e2, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12,
    "thousands": 1e3, "millions": 1e6, "billions": 1e9, "trillions": 1e12,
    "k": 1e3, "m": 1e6, "mn": 1e6, "b": 1e9, "bn": 1e9, "tn": 1e12, "lakh": 1e5, "crore": 1e7,
    "mio": 1e6, "millionen": 1e6, "mrd": 1e9, "milliarden": 1e9, "milliard": 1e9, "milliards": 1e9, "millones": 1e6,
}
_SMALL = {"십": 10, "백": 100, "천": 1e3, "十": 10, "百": 100, "千": 1e3}  # sip baek cheon
_BIG = {"만": 1e4, "억": 1e8, "조": 1e12,  # man eok jo
        "万": 1e4, "萬": 1e4, "億": 1e8, "亿": 1e8, "兆": 1e12}
_S, _B = "".join(_SMALL), "".join(_BIG)

_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}

# Percentage points come first: "%p" and "%포인트" also start like a percentage.
_UNIT = (
    r"(?:(?P<bp>\s?(?:basis[\s-]points?|bps?)\b)"
    r"|(?P<pp>[\s-]?percentage[\s-]points?\b|\s?%[\s-]?points?\b|\s?%p\b|\s?p\.?p\.?(?![a-z])"
    r"|\s?(?:%|퍼센트)\s?포인트|\s?%p|\s?Prozentpunkte?n?\b|\s?points? de pourcentage\b"
    r"|\s?(?:%|パーセント)?ポイント|\s?个百分点)"
    r"|(?P<pct>\s?[%％]|[\s-]?percent\b|\s?per\s?cent\b|\s?퍼센트|\s?Prozent\b|\s?pour\s?cent\b"
    r"|\s?por\s?ciento\b|\s?パーセント))")
_SCALE = r"(?P<scale>" + "|".join(sorted(_SCALES, key=len, reverse=True)) + r")(?![a-z])\.?"
_DIGITS = r"(?:\d{1,3}(?:[  '’]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)*|\.\d+)"
_CJK_PART = rf"{_DIGITS}(?:[{_S}]{{0,2}}\s?[{_B}]|[{_S}])"
_START = r"(?<![A-Za-zÀ-ɏ0-9_])(?<!\d[.,])(?<!(?-i:[A-Z])-)"  # not "P100", "COVID-19" or the 5 of "1.5"
_NUMBER = re.compile(
    rf"{_START}(?P<sign>(?<![^\s(\[|:])[-+−](?=[$€£¥₩\d.]))?(?P<money>[$€£¥₩])?\s?"
    rf"(?:(?P<cjk>{_CJK_PART}(?:\s?{_CJK_PART})*(?:\s?\d[\d,]*(?![\d.,]*[{_S}{_B}%년월일]))?)|(?P<num>{_DIGITS}))"
    rf"(?:{_UNIT}|[\s-]?{_SCALE})?", re.IGNORECASE)
_SPELLED = re.compile(
    rf"\b(?:(?P<tens>{'|'.join(_TENS)})(?:[\s-]+(?P<ones>{'|'.join(list(_WORDS)[1:10])}))?|(?P<small>{'|'.join(_WORDS)}))\b"
    rf"(?:{_UNIT}|\s(?P<scale>hundred|thousand|million|billion|trillion)\b)?", re.IGNORECASE)
_TABLE_SCALE = re.compile(r"(?:\bin\s+(?:[\w$.]+\s+){0,3}?|[($€£]\s?)(thousands|millions|billions|trillions)\b", re.IGNORECASE)
_TABLE_SCALE_CJK = re.compile(rf"단위\s*[:：]?\s*([{_S}]*)([{_B}]?)")  # "danwi: baekman won"

_ABOUT = re.compile(r"(?:\babout|\baround|\broughly|\bapproximately|\bsome|~|약|대략)\s*$", re.IGNORECASE)
_OVER = re.compile(r"(?:\bover|\bmore than|\bat least|\babove|\bexceed(?:s|ed|ing)?)\s*$", re.IGNORECASE)
_UNDER = re.compile(r"(?:\bnearly|\balmost|\bunder|\bless than|\bbelow|\bfewer than|\bup to)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Number:
    value: float
    step: float  # size of the last written digit, used for rounding
    unit: str  # "", "%", "pp" (percentage points), "pt" (points of any kind) or "frac" (a share, 0 to 1)
    signed: bool
    text: str
    digits: float  # as written, without "million" and the like
    hedge: str = ""  # "about", "over" or "under"


def parse_digits(raw: str) -> tuple[float, float]:
    """Value and step of a number written with any common separators."""
    raw = re.sub(r"[  '’]", "", raw)
    last = max(raw.rfind("."), raw.rfind(","))
    if last == -1:
        return float(raw), 1.0
    mark, whole, tail = raw[last], raw[:last], raw[last + 1:]
    other = "," if mark == "." else "."
    grouped = mark in whole or (mark == "," and other not in whole and len(tail) == 3 and 1 <= len(whole) <= 3)
    if grouped:  # 1,234 or 1.234.567
        return float(re.sub(r"[.,]", "", raw)), 1.0
    return float((re.sub(r"[.,]", "", whole) or "0") + "." + tail), 10.0 ** -len(tail)


def _parse_cjk(raw: str) -> tuple[float, float]:
    """"2조 2,506억" -> 2.2506e12. Parts are added; the last part sets the step."""
    total, step = 0.0, 1.0
    for m in re.finditer(rf"({_DIGITS})([{_S}]*)\s?([{_B}]?)", raw):
        value, step = parse_digits(m[1])
        scale = _BIG.get(m[3], 1.0)
        for ch in m[2]:
            scale *= _SMALL[ch]
        total += value * scale
        step *= scale
    return total, step


def _hedge(text: str, start: int) -> str:
    before = text[max(0, start - 20):start]
    return ("about" if _ABOUT.search(before) else "over" if _OVER.search(before)
            else "under" if _UNDER.search(before) else "")


_PARTS = {"half": 2, "halves": 2, "third": 3, "quarter": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
          "ninth": 9, "tenth": 10}
_COUNT = r"(?:\d{1,3}|" + "|".join(list(_WORDS)[1:13]) + ")"
_FRACTION = re.compile(
    rf"\b(?P<a>{_COUNT})\s(?:in|out\sof)(?:\severy)?\s(?P<b>{_COUNT}|twenty|a?\s?hundred)\b(?![.,]?\d|\s?%)"  # three in ten
    rf"|\b(?P<n>{'|'.join(list(_WORDS)[2:10])})[\s-](?P<parts>thirds|quarters|fifths|sixths|sevenths|eighths|ninths|tenths)\b"
    r"|(?:\b(?:an?|one)[\s-](?P<part>third|quarter|fifth|sixth|seventh|eighth|ninth|tenth)|\b(?P<half>half))\b"
    r"(?=\s(?:of|more|less|fewer|higher|lower|larger|smaller|as|in|over|between|since|the)\b|\s?[.,;)]|$)"
    r"|(?P<kb>\d+)\ubd84\uc758\s?(?P<ka>\d+)|(?P<kb2>\d+)\uba85\s?\uc911\s?(?P<ka2>\d+)\uba85", re.IGNORECASE)


def _split_fractions(text: str) -> tuple[list[Number], str]:
    """Shares such as "three in ten" or "a quarter of", and the text without them."""
    def amount(word: str) -> float:
        word = word.lower()
        return float(word) if word.isdigit() else 100.0 if "hundred" in word else float(_WORDS.get(word, _TENS.get(word, 0)))

    found, rest = [], text
    for m in _FRACTION.finditer(text):
        if m["half"] and re.search(r"\b(?:first|second|latter|other|better)\s$", text[:m.start()], re.IGNORECASE):
            continue  # "the first half of 2024" is a period
        if m["part"] and not re.match(r"\s(?:of|more|less|fewer|higher|lower|larger|smaller)\b", text[m.end():]) \
                and not re.search(r"\bby\s$", text[:m.start()], re.IGNORECASE):
            continue  # "a third, better model"
        a, b = ((amount(m["a"]), amount(m["b"])) if m["a"] else (amount(m["n"]), float(_PARTS[m["parts"][:-1].lower()])) if m["n"]
                else (1.0, 2.0) if m["half"] else (1.0, float(_PARTS[m["part"].lower()])) if m["part"]
                else (float(m["ka"] or m["ka2"]), float(m["kb"] or m["kb2"])))
        if 0 < a < b:
            found.append(Number(a / b, 0.0, "frac", False, m.group().strip(), a / b, _hedge(text, m.start())))
            rest = rest[:m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
    return found, rest


def _share_matches(share: Number, source: Number) -> bool:
    """"three quarters" fits 76%, 0.758 and 3 in 4."""
    values = [source.value] if source.unit == "frac" else [source.value / 100] if source.unit == "%" else [source.value, source.value / 100]
    low, high = {"": (-.02, .02), "about": (-.04, .04), "over": (-.001, .1), "under": (-.06, .001)}[share.hedge]
    return any(low - 1e-9 <= abs(v) - share.value <= high + 1e-9 for v in values)


def _finish(m: re.Match, text: str, value: float, step: float, digits: float, signed: bool) -> Number:
    unit = "pp" if m["pp"] or m["bp"] else "%" if m["pct"] else ""
    if m["bp"]:
        value, step = value / 100, step / 100
    if not unit and re.match(r"[\s-]points?\b", text[m.end():m.end() + 8], re.IGNORECASE):
        unit = "pt"
    hedge = _hedge(text, m.start())
    if text[m.end():m.end() + 1] == "여":  # "-yeo", "a little over"
        hedge = "over"
    return Number(value, step, unit, signed, m.group().strip(), digits, hedge)


_JOINED = re.compile(r"\s?(?:to|and|or|-|\u2013|\u2014|~|\uc5d0\uc11c|\ubc0f)\s?", re.IGNORECASE)


def numbers_in(text: str) -> list[Number]:
    """Numbers written with digits. In "$9.3 to $10.9 billion" both are billions."""
    found, ends = [], []
    for m in _NUMBER.finditer(text):
        word = (m["scale"] or "").lower()
        if m["cjk"]:
            value, step = _parse_cjk(m["cjk"])
            digits = parse_digits(re.match(_DIGITS, m["cjk"])[0])[0]
        else:
            value, step = parse_digits(m["num"])
            digits = value
        if word:
            # A lone letter is a scale in "$5m", "36M" and "113k", but "0.20 m" is metres.
            attached = text[m.end("num"):m.start("scale")] == "" if m["num"] else False
            if len(word) > 1 or m["money"] or (attached and m["scale"] in ("K", "M", "B", "k")):
                value, step = value * _SCALES[word], step * _SCALES[word]
        sign = -1 if m["sign"] in ("-", "−") else 1
        number = _finish(m, text, sign * value, step, digits, bool(m["sign"]))
        factor = abs(value / digits) if digits else 1.0
        if found and factor > 1 and _JOINED.fullmatch(text[ends[-1]:m.start()]):
            last = found[-1]
            if last.unit == "" and abs(last.value) == last.digits and not (1900 <= last.value <= 2100 and last.step == 1):
                found[-1] = replace(last, value=last.value * factor, step=last.step * factor)
        found.append(number)
        ends.append(m.end())
    return found


def spelled_numbers(text: str) -> list[Number]:
    """English number words, zero to ninety-nine, optionally with a scale."""
    found = []
    for m in _SPELLED.finditer(text):
        digits = (_TENS[m["tens"].lower()] + _WORDS.get((m["ones"] or "zero").lower(), 0) if m["tens"]
                  else _WORDS[m["small"].lower()])
        scale = _SCALES[m["scale"].lower()] if m["scale"] else 1.0
        found.append(_finish(m, text, digits * scale, scale, float(digits), False))
    return found


def _round_step(value: float, step: float) -> float:
    """Size of the last non-zero digit: 1000 for 4,000."""
    while value and abs(value / (step * 10) - round(value / (step * 10))) < 1e-9:
        step *= 10
    return step


def matches(claim: Number, source: Number, table_scales: tuple[float, ...] = ()) -> bool:
    """True when the claimed number is the source number, or fairly rounds or describes it."""
    if claim.unit == "frac":
        return _share_matches(claim, source)
    points = {claim.unit, source.unit}
    if source.unit and claim.unit != source.unit and points not in ({"pt", "pp"}, {"pt", ""}):  # cells often carry no unit
        return False
    for scale in (1.0, *table_scales):
        if scale != 1.0 and source.unit:
            continue
        a, b = claim.value, source.value * scale
        if not (claim.signed and source.signed):
            a, b = abs(a), abs(b)
        slack = 1e-9 * max(1.0, abs(a), abs(b))
        if abs(a - b) <= slack:
            return True
        if claim.step > source.step * scale and abs(a - b) <= claim.step / 2 + slack:
            return True
        if claim.hedge and a:
            room = _round_step(a, claim.step)
            if claim.hedge == "about" and abs(a - b) <= min(room / 2, a / 10) + slack:
                return True
            if claim.hedge == "over" and 0 < b - a < min(room, a / 4):
                return True
            if claim.hedge == "under" and 0 < a - b < min(room, a / 10):
                return True
    return False


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.USub: operator.neg}


def calculate(expression: str) -> tuple[float, list[float]]:
    """Evaluate + - * / arithmetic. Returns the result and every constant used."""
    constants: list[float] = []

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            constants.append(float(node.value))
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.operand))
        raise InputError(f"calc may only use numbers and + - * / ( ): {expression!r}")

    try:
        return walk(ast.parse(expression, mode="eval").body), constants
    except (SyntaxError, ZeroDivisionError, RecursionError) as error:
        raise InputError(f"calc cannot be evaluated: {expression!r} ({error})") from error


def table_scales(quotes: list[str]) -> tuple[float, ...]:
    """Scales announced in headings, such as "in millions" or "(단위: 억원)"."""
    found = {_SCALES[s.lower()] for q in quotes for s in _TABLE_SCALE.findall(q)}
    for small, big in (pair for q in quotes for pair in _TABLE_SCALE_CJK.findall(q)):
        scale = _BIG.get(big, 1.0)
        for ch in small:
            scale *= _SMALL[ch]
        found.add(scale)
    return tuple(sorted(found - {1.0}))


_SHORT_YEAR = re.compile(r"(?<![\d\w])['\u2018\u2019](\d\d)(?![\d%,])")
_DOTTED_DATE = re.compile(r"(?<![\d.,])((?:19|20)\d\d)\.\s?(1[0-2]|0?[1-9])(?:(\.)\s?(3[01]|[12]\d|0?[1-9])?)?(?![\d%])")
_SPACED = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+(?![\d.,])")
_RATE_BASE = re.compile(r"(?:\bper|\bevery|\bout of|\bin)\s*$", re.IGNORECASE)


def _full_years(text: str) -> str:
    """'26 -> 2026 and '26.9 -> 2026 9, so that short and full dates compare equal."""
    short = {m.start() for m in _SHORT_YEAR.finditer(text)}
    out = _SHORT_YEAR.sub(lambda m: ("20" if int(m[1]) < 70 else "19") + m[1], text)
    return _DOTTED_DATE.sub(lambda m: " ".join(filter(None, (m[1], m[2], m[4]))) + " ", out) if short else out


def _readings(text: str) -> list[Number]:
    """All numbers in a piece of evidence, including other plausible ways to read it."""
    variants = {text, _DOTTED_DATE.sub(lambda m: " ".join(filter(None, (m[1], m[2], m[4]))) + " ", text),
                _SPACED.sub(lambda m: m[0].replace(" ", ""), text)}  # "610 000" may be one number or two cells
    return [n for v in variants for n in (*_split_fractions(v)[0], *numbers_in(v), *spelled_numbers(v))]


def _is_rate_base(text: str, number: Number, constants: list[float]) -> bool:
    """The 100,000 of "129 per 100,000" is proven by a calc that multiplies by it."""
    if f"{number.value:g}".strip("0.e+123456789") or number.unit:
        return False
    at = text.find(number.text)
    after = text[at + len(number.text):at + len(number.text) + 8]
    if re.match(r"\s?[\uac00-\ud7a3]{0,3}\ub2f9", after) and number.value == 1:  # "1-in-dang", per head
        return True
    related = _RATE_BASE.search(text[max(0, at - 12):at]) or re.match(r"\s?[\uac00-\ud7a3]{0,3}\s?\ub2f9", after)
    product = 1.0
    for value in constants:
        if value in CONVERSIONS and value not in (24, 60, 365):
            product *= value
    return bool(related) and number.value > 1 and number.value in (*constants, product)


def missing_numbers(text: str, quotes: list[str], calcs: list[str] | str | None = None,
                    count: int | None = None) -> tuple[list[str], str | None]:
    """Numbers in text that the evidence does not contain, plus a problem with calc if any."""
    text, quotes = _full_years(text), [_full_years(q) for q in quotes]
    text = _SPACED.sub(lambda m: m[0].replace(" ", ""), text)
    pool = [n for q in quotes for n in _readings(q)]
    scales = table_scales(quotes)
    known = [abs(v) for n in pool for v in (n.value, n.digits, *(n.value * s for s in scales))]
    used: list[float] = []
    for calc in [calcs] if isinstance(calcs, str) else calcs or []:
        result, constants = calculate(calc)
        for value in constants:
            if value not in CONVERSIONS and not any(abs(value - k) <= 1e-9 * max(1.0, value) for k in known):
                return [], f"calc uses {value:.15g}, which is not in the evidence"
        used += constants
        pool.append(Number(result, 0.0, "", False, calc, result))
    if count:
        pool.append(Number(float(count), 1.0, "", False, "count", float(count)))
    # "one" is rarely a count, so it is only checked with a unit or scale.
    shares, rest = _split_fractions(text)
    stated = shares + numbers_in(rest) + [n for n in spelled_numbers(rest) if n.unit or n.value > 1]
    return [n.text for n in stated
            if not any(matches(n, s, scales) for s in pool) and not _is_rate_base(text, n, used)], None


def states_numbers(text: str) -> bool:
    return bool(_split_fractions(text)[0] or numbers_in(text) or [n for n in spelled_numbers(text) if n.value > 1])


def list_numbers(quotes: list[str], limit: int = 15) -> str:
    """What the script read in the evidence, to explain a failed check."""
    seen = list(dict.fromkeys(n.text for q in quotes for n in _readings(_full_years(q))))
    return ", ".join(seen[:limit]) + (", ..." if len(seen) > limit else "") or "none"
