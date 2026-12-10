# Factlight

**Your AI wrote a report. See which claims the sources actually back.**

English · [한국어](README.ko.md)

Factlight is an agent skill. It checks a report against its sources, which can be your files or the web pages the report links to, and highlights the evidence in the original document. You get one HTML file that opens anywhere.

![A report on the left with wrong claims marked in red. On the right, the page of the research paper with the passage that gives the correct result highlighted.](docs/demo.gif)

**[Try the live demo](https://openbailey.github.io/factlight/)**, no install needed. It checks 47 claims against seven research papers (131 pages). We planted the errors in the report.

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and an agent that supports skills, such as Claude Code, Codex or Cursor.

```bash
npx skills add openbailey/factlight
```

Or as a Claude Code plugin:

```bash
claude plugin marketplace add openbailey/factlight
claude plugin install factlight@factlight
```

Then ask your agent:

> Fact-check report.md against ./sources

If the report cites web pages, as research reports from AI tools do, no source folder is needed:

> Fact-check research.md against the pages it links to

Factlight downloads the linked pages and PDFs and checks each claim against them. You see which links really say what the report claims, and which could not be opened.

Your agent does the reading, so there is no extra API key or server. The files go only where your agent already sends them.

In a test from a fresh install, Claude Sonnet checked a 20-claim briefing against two papers (26 pages) in about a minute. In another test it checked an 11-claim report against the three web pages it cited in 45 seconds. It found the three errors we had planted, reported the one link that did not open, and noted one claim that cited the wrong page.

## What it reads

| | Formats |
|---|---|
| Sources | PDF, Word, PowerPoint, Excel, CSV, HTML, Markdown, text, HWPX, and public web pages or PDFs that the report links to |
| Reports | Markdown, text, Word, PowerPoint, HTML, HWPX |

It understands numbers the way people write them: `$4.2 billion` and `4,217 million`, `34%` and "thirty-four percent", "three in ten" and 29%, `1.234,5`, `2조 2,506억`.

## How it works

1. Your agent splits the report into claims and looks for passages that prove or disprove each one.
2. A script looks up every passage in the source file and compares the numbers.
3. If that check fails, the claim is marked as unconfirmed. The script can refuse the AI's verdict but never improve it.

| Mark | Meaning |
|---|---|
| ✓ Supported | The evidence is in the source, and the numbers match. |
| ✕ Contradicted | The evidence is in the source, and it says something else. |
| ! Unconfirmed | The AI found evidence, but the script could not confirm it. |
| ? No source | Nothing in your files backs the claim. |

The script confirms evidence and numbers. Whether a passage means the same as the claim is judged by the AI, so read the highlighted passage before you rely on it.

## How well it works

We had separate AI agents write reports with planted errors, such as the right number from the wrong year, percent instead of percentage points, or a target presented as a result. Other agents then ran Factlight without seeing the answers (December 2026, one run each).

| Test | Wrong claims caught | Correct claims supported | Claims without a source recognized |
|---|---:|---:|---:|
| Four topics, 14 files, English and Korean | 36 of 36 | 42 of 52 | 12 of 12 |
| New topic, after fixes, Claude Opus 5.5 | 14 of 14 | 22 of 22 | 4 of 4 |
| New topic, after fixes, a Claude Haiku model | 14 of 14 | 22 of 22 | 4 of 4 |

No correct claim was called wrong. The 10 correct claims missed in the first row were refused by our script, which could not read notations such as "three quarters" or `610 000`. We fixed that before the second test.

In these tests the AI's own final verdicts were all correct, so the script had no mistakes to catch. To see what it adds when the AI is wrong, we changed a number in claims that had been judged correct and kept the old verdict. The script refused 242 of 266 such claims (91%). It is weakest at percent versus percentage points (7 of 15), because table cells often have no unit. Some of these claims were also used to improve the script.

These are small tests with AI-written reports. Expect more mistakes on messy documents. Everything needed to repeat them is in [`evals/`](evals).

## Limits

- Scanned pages and old formats such as `.doc`, `.xls` and `.hwp` are not read. The page lists what was skipped.
- Web pages that need a login or build their text with JavaScript cannot be read. The page lists them. You can save such a page from your browser as PDF and add it to the sources. Addresses inside a private network are never opened.
- It checks a report against the files you give it, not against the world. If a source is wrong, a wrong claim can be "supported".
- The HTML file contains images or text of the cited pages. Do not share it if you may not share the source.

## Contributing

Bug reports with a small example file help most, especially a correct claim that ends up unconfirmed. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[Apache-2.0](LICENSE). The demo shows pages from seven papers in the [ACL Anthology](https://aclanthology.org/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) with highlights added. They are [listed in the report](examples/ai-trust-papers/report.md#papers). The authors are not involved in this project.
