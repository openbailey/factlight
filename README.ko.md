# Factlight

**AI가 쓴 보고서, 어디까지 사실인지 원문에서 바로 확인하세요.**

[English](README.md) · 한국어

Factlight는 AI 에이전트용 스킬입니다. 보고서를 원본 파일과 대조하고, 근거를 원본 문서 위에 형광펜처럼 표시합니다. 결과는 어디서나 열리는 HTML 파일 하나입니다.

![왼쪽 보고서에 틀린 주장이 빨간색으로 표시되고, 오른쪽 논문 원문에 올바른 내용이 강조된 화면](docs/demo.gif)

**[설치 없이 데모 보기](https://openbailey.github.io/factlight/)** 논문 7편(131쪽)과 주장 47개를 대조한 영어 예제입니다. 틀린 주장은 일부러 넣었습니다.

## 설치

[uv](https://docs.astral.sh/uv/getting-started/installation/)와 스킬을 지원하는 에이전트(Claude Code, Codex, Cursor 등)가 필요합니다.

```bash
npx skills add openbailey/factlight
```

Claude Code 플러그인으로 설치할 수도 있습니다.

```bash
claude plugin marketplace add openbailey/factlight
claude plugin install factlight@factlight
```

그다음 에이전트에게 이렇게 말하세요.

> report.md를 ./sources와 대조해서 팩트체크해 줘

문서는 쓰던 에이전트가 읽으므로 별도 API 키나 서버가 필요 없습니다. 파일도 원래 에이전트가 보내던 곳 외에는 전송되지 않습니다.

새로 설치한 상태에서 시험해 보니 Claude Sonnet이 주장 20개짜리 요약 보고서를 논문 2편(26쪽)과 대조하는 데 1분 정도 걸렸습니다.

## 지원 형식

| | 형식 |
|---|---|
| 원문 | PDF, Word, PowerPoint, Excel, CSV, HTML, Markdown, 텍스트, HWPX |
| 보고서 | Markdown, 텍스트, Word, PowerPoint, HTML, HWPX |

`2조 2,506억`과 `약 2.3조`, `'26년`과 `2026년`, `34%`와 "thirty-four percent"처럼 표기가 달라도 같은 숫자로 읽습니다. `2%`와 `2%포인트`는 구분합니다.

## 작동 방식

1. 에이전트가 보고서를 주장 단위로 나누고, 각 주장을 뒷받침하거나 반박하는 부분을 찾습니다.
2. 스크립트가 그 부분이 정말 원문에 있는지 찾아보고 숫자를 비교합니다.
3. 확인되지 않으면 "확인 필요"로 표시합니다. 스크립트는 AI의 판정을 거부할 수만 있고, 더 좋게 바꿀 수는 없습니다.

| 표시 | 뜻 |
|---|---|
| ✓ 맞음 | 근거가 원문에 있고 숫자가 일치합니다. |
| ✕ 틀림 | 근거가 원문에 있고, 보고서와 다르게 말합니다. |
| ! 확인 필요 | AI는 근거를 찾았지만 스크립트가 확인하지 못했습니다. |
| ? 근거 없음 | 제공한 파일에 근거가 없습니다. |

스크립트는 근거와 숫자만 확인합니다. 의미가 같은지는 AI가 판단하므로, 중요한 내용은 강조된 원문을 직접 읽어보세요.

정확도 시험 결과와 한계는 [영문 README](README.md#how-well-it-works)에 있습니다. 스캔 문서와 `.hwp`, `.doc`, `.xls`는 읽지 못하며, 읽지 못한 파일은 결과 화면에 표시됩니다.

## 라이선스

[Apache-2.0](LICENSE). 데모에 쓴 논문은 [보고서 끝](examples/ai-trust-papers/report.md#papers)에 적혀 있습니다(CC BY 4.0, 강조 표시 추가).
