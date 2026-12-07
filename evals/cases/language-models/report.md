# From the Transformer to Llama 2: How Language Models Grew

## The Transformer

The 2017 paper that introduced the Transformer credits Jakob Uszkoreit with proposing scaled dot-product attention and multi-head attention. After twelve hours of training on eight GPUs, the base version of the model scored 28.4 BLEU on the WMT 2014 English-to-German test. The big version had about 213 million parameters, a little more than three times as many as the base version. The architecture also transferred to English constituency parsing, where it beat the BerkeleyParser even when trained on only some forty thousand Wall Street Journal sentences.

## BERT

BERT's larger variant stacks 24 layers, four times the depth of the original Transformer's encoder. It was pre-trained on roughly 3.3 billion words, about three quarters of which came from English Wikipedia. During that stage, just one and a half percent of all tokens were swapped for a random word. Google later released a multilingual edition of BERT that covered 104 languages.

On the official GLUE leaderboard, BERT's score of 80.5 was a relative improvement of 7.7 percent over OpenAI GPT's result. In an ablation test, putting a BiLSTM on top of the left-to-right version of the model lowered its SQuAD score. For named entity recognition, using the concatenated top four hidden layers as fixed features came within three tenths of an F1 point of fine-tuning the whole base model on the development set.

## GPT-3

OpenAI's original paper described eight sizes of GPT-3, and the largest has 1,400 times as many parameters as the smallest. Measured by raw token count, Common Crawl supplied 60 percent of the text in its pre-training datasets. When 80 people in the United States were asked whether short articles had been written by a human or by GPT-3, they did only slightly better than chance. By March 2021, more than 300 applications were running on GPT-3 through OpenAI's API.

## Llama 2

Meta's Llama 2 models accept up to 4,096 tokens of context, twice the window of GPT-3.

- Every size in the family, from 7B to 70B, uses grouped-query attention.
- The 70B model alone accounted for more than half of the estimated carbon emissions from pretraining the family.
- On the HumanEval coding benchmark, the 70B model came out ahead of GPT-3.5.
- Meta stopped collecting annotations for supervised fine-tuning after gathering roughly 27,500 of them.
- Among the fine-tuned chat models, the 34B version rather than the 70B one posted the family's best TruthfulQA score.

The authors demonstrate that a larger volume of pretraining data caused the higher toxicity they measured in the pretrained 13B and 70B models. Over several rounds of red teaming, the number of prompts per person per hour that drew a violating response from the 7B model fell by three quarters. Even when tuned with all of the safety data, the chat model wrongly refused about one in twenty prompts in the helpfulness test set. Within a week of the release, Meta had received more than 150,000 download requests for the models.
