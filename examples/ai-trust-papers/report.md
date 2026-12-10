# Can you trust what AI writes?

*A demo report on seven research papers. Some claims are wrong on purpose: click an underlined claim to see the passage in the paper. The page was made with [Factlight](https://github.com/openbailey/factlight), a skill that lets your AI agent check a report against its sources.*

## In short

- AI search engines back only about half of their sentences with citations.
- Models make things up even when they are given the right documents. This happened in 43.1% of the answers in one study.
- Larger context windows solve the problem.

## How often are the facts wrong?

FActScore splits a text into short facts and counts how many of them a reliable source supports. On biographies, InstructGPT scored 42.5%, ChatGPT 58.3% and PerplexityAI 71.5%. ChatGPT fell from 80% to 16% as the people became less well known. In all models, most errors came at the beginning of the text.

Checking one biography by hand cost $4. An automatic version of the score has an error rate below 2%. The authors used it on 6,500 texts, which would have cost $26,000 to check by hand.

Another team had GPT-3 write 238 passages about people. Annotators rated only 516 of the 1,908 sentences as accurate. About four in ten contained major errors.

## Do citations help?

Researchers at Stanford sent 1,450 queries to each of four AI search engines. On average, 51.5% of the sentences were fully supported by their citations, and 74.5% of the citations supported their sentence.

| Search engine | Sentences fully supported | Citations that support their sentence |
|---|---:|---:|
| Bing Chat | 58.7% | 89.5% |
| NeevaAI | 67.6% | 72.0% |
| perplexity.ai | 68.7% | 77.2% |
| YouChat | 11.1% | 63.6% |

Answers that seemed more helpful also had more accurate citations. Bing Chat received the lowest rating for fluency, 4.40.

The ALCE benchmark points the same way. On its ELI5 questions, even the best models lacked complete citation support 50% of the time. Adding citations after the answer was written did not fix this: on ASQA, citation recall was 47% lower than when the model saw the passages first. The best open model, LLaMA-2-70B-Chat, was about as correct as the OpenAI models but cited less well.

## Does more context help?

Models use information best when it is at the beginning or end of the input. When it was in the middle, the accuracy of GPT-3.5-Turbo could drop by more than 20%. In the worst case it did worse than with no documents at all, where it reached 56.1%.

More documents add little. Going from 20 to 50 documents improved GPT-3.5-Turbo by about 15%. Asking the question both before and after the data gave near-perfect results on a simple lookup task, but hardly changed the results on questions about documents.

## Can errors be caught?

RAGTruth contains nearly 18,000 answers from six models, checked by hand. Writing text from structured data went wrong most often: 68.6% of these answers contained a hallucination, compared with 29.1% in question answering. GPT-4 hallucinated least often.

- **Large model as a judge:** GPT-4-turbo reached an average F1 score of 63.4%.
- **Small trained model:** Llama-2-13B, trained on this data, reached 78.7%. Using it to choose between two answers cut hallucinations by 63.2% for every model tested.
- **Asking again:** SelfCheckGPT compares several answers from the same model and needs no external database. Its best variant reached a correlation of 78.32 with human ratings.
- **RAGAs:** Its faithfulness score agreed with human judges in 95% of comparisons, but context relevance was the hardest to judge.

Most companies that use AI search now run checks like these.

## Papers

- Min et al., [FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation](https://aclanthology.org/2023.emnlp-main.741/)
- Manakul et al., [SelfCheckGPT: Zero-Resource Black-Box Hallucination Detection for Generative Large Language Models](https://aclanthology.org/2023.emnlp-main.557/)
- Liu, Zhang and Liang, [Evaluating Verifiability in Generative Search Engines](https://aclanthology.org/2023.findings-emnlp.467/)
- Gao et al., [Enabling Large Language Models to Generate Text with Citations](https://aclanthology.org/2023.emnlp-main.398/) (ALCE)
- Liu et al., [Lost in the Middle: How Language Models Use Long Contexts](https://aclanthology.org/2024.tacl-1.9/)
- Niu et al., [RAGTruth: A Hallucination Corpus for Developing Trustworthy Retrieval-Augmented Language Models](https://aclanthology.org/2024.acl-long.585/)
- Es et al., [RAGAs: Automated Evaluation of Retrieval Augmented Generation](https://aclanthology.org/2024.eacl-demo.16/)

The papers are used under the [Creative Commons Attribution license](https://creativecommons.org/licenses/by/4.0/). Highlights were added to the pages. The authors are not involved in this demo.
