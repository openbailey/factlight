# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdfium2>=5,<6", "pillow>=10,<13", "markdown-it-py>=3,<5", "openpyxl>=3.1,<4"]
# ///
"""What do the code checks add if the AI is wrong? Take claims that an agent called supported, change one
number in each, keep the (now wrong) verdict and evidence, and count how many the code refuses.

  uv run evals/mutate.py CASE_DIR...     # each with sources/ and claims.json (or claims.first.json)
"""
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/factlight/scripts"))
from factlight_lib.check import check_claim, load_claims  # noqa: E402
from factlight_lib.documents import load_sources  # noqa: E402
from factlight_lib.numbers import numbers_in  # noqa: E402


def mutations(text: str, rng: random.Random):
    for number in numbers_in(text):
        raw = number.text
        digits = [i for i, c in enumerate(raw) if c.isdigit()]
        year = number.step == 1 and 1900 <= number.value <= 2100
        if year:
            yield "other year", text.replace(raw, raw.replace(str(int(number.value)), str(int(number.value) - 1)), 1)
            continue
        i = digits[0]
        other = rng.choice([d for d in "123456789" if d != raw[i]])
        yield "other digit", text.replace(raw, raw[:i] + other + raw[i + 1:], 1)
        if len(digits) > 1 and raw[digits[0]] != raw[digits[1]] and raw[digits[1]] != "0":
            a, b = digits[:2]
            swapped = list(raw)
            swapped[a], swapped[b] = raw[b], raw[a]
            yield "swapped digits", text.replace(raw, "".join(swapped), 1)
        for old, new in (("million", "billion"), ("billion", "million"), ("억", "만"), ("조", "억"), ("만", "억")):
            if old in raw:
                yield "other scale", text.replace(raw, raw.replace(old, new, 1), 1)
                break
        if number.unit == "%":
            yield "percent as points", text.replace(raw, raw.rstrip("%").replace(" percent", "") + " percentage points", 1)


def main(folders: list[str]) -> None:
    rng, caught, total, kept, proposed, missed = random.Random(7), Counter(), Counter(), 0, 0, []
    for folder in map(Path, folders):
        sources, _ = load_sources(folder / "sources")
        first = folder / "claims.first.json"
        for claim in load_claims(first if first.exists() else folder / "claims.json"):
            if claim["verdict"] != "supported":
                continue
            proposed += 1
            result = check_claim(claim, sources)
            if result["verdict"] != "supported":
                print(f"refused unchanged: {claim['text'][:90]!r} {result['notes']}")
                continue
            kept += 1
            for kind, text in mutations(claim["text"], rng):
                total[kind] += 1
                if check_claim({**claim, "text": text}, sources)["verdict"] == "supported":
                    missed.append(f"{kind}: {text[:110]}")
                else:
                    caught[kind] += 1
    print(f"\nunchanged claims accepted: {kept}/{proposed}")
    for kind in total:
        print(f"{kind:20}{caught[kind]:>4}/{total[kind]}")
    print(f"{'all changes refused':20}{sum(caught.values()):>4}/{sum(total.values())}\n\nmissed:\n" + "\n".join(missed))


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 1 else sys.exit(__doc__)
