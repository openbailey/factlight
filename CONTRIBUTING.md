# Contributing

## Report a problem

The most useful report is a small source file, one sentence from the report, and what you expected. Remove anything confidential first.

## Change the code

```bash
uv run tests/test_factlight.py
```

| File in `skills/factlight/` | Job |
|---|---|
| `SKILL.md` | What the agent is told to do |
| `scripts/factlight_lib/documents.py` | Reads each format into one model. To add a format, write a reader and list it in `READERS`. |
| `scripts/factlight_lib/numbers.py` | Reads and compares numbers |
| `scripts/factlight_lib/check.py` | Accepts or refuses a verdict |
| `assets/report.html` | The result page |

Two rules matter most:

- The script may refuse a verdict but must never turn it into a better one.
- A new number notation needs two tests: one where the numbers match and one where they do not.

## Measure accuracy

```bash
uv run evals/run.py prepare /tmp/eval          # reports with planted errors, and their sources
# let an agent that cannot see evals/ run the skill in each folder
uv run evals/run.py score /tmp/eval            # compare with the answer key
uv run evals/mutate.py /tmp/eval/households    # change numbers in correct claims and count refusals
```

## Rebuild the demo

Download the Federal Reserve reports for [2022](https://www.federalreserve.gov/publications/files/2022-report-economic-well-being-us-households-202305.pdf) and [2023](https://www.federalreserve.gov/publications/files/2023-report-economic-well-being-us-households-202405.pdf) as `fed-2022.pdf` and `fed-2023.pdf`, put them in a folder with `examples/household-finances/population.csv`, and run:

```bash
uv run skills/factlight/scripts/factlight.py build examples/household-finances/report.md \
  --sources FOLDER --claims examples/household-finances/claims.json -o docs/index.html
```
