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
| `scripts/factlight_lib/web.py` | Downloads the web pages a report links to |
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

The demo checks [a report](examples/ai-trust-papers/report.md) with planted errors against seven papers. Download them and build the page:

```bash
mkdir -p /tmp/papers
while read -r name id; do
  curl -fL "https://aclanthology.org/$id.pdf" -o "/tmp/papers/$name.pdf"
  echo "\"$name.pdf\": \"https://aclanthology.org/$id/\","
done <<'EOF' | sed '1s/^/{/; $s/,$/}/' > /tmp/papers/factlight-urls.json
factscore 2023.emnlp-main.741
selfcheckgpt 2023.emnlp-main.557
verifiability 2023.findings-emnlp.467
alce 2023.emnlp-main.398
lost-in-the-middle 2024.tacl-1.9
ragtruth 2024.acl-long.585
ragas 2024.eacl-demo.16
EOF
uv run skills/factlight/scripts/factlight.py build examples/ai-trust-papers/report.md \
  --sources /tmp/papers --claims examples/ai-trust-papers/claims.json \
  --social-image https://openbailey.github.io/factlight/social-preview.png -o docs/index.html
```
