# The Transformer paper in brief

The Transformer reached 28.4 BLEU on the WMT 2014 English-to-German task. That beat the best earlier results, including ensembles, by more than 2 BLEU. The big model was trained for 5.3 days on eight P100 GPUs. The base model needed only 12 hours of training. The English-German dataset held about 36 million sentence pairs.

The authors used the Adam optimizer with 4,000 warmup steps. Label smoothing improved perplexity as well as BLEU. Training the big model cost roughly $150,000 in cloud computing fees. The base model scored 27.3 BLEU on English-to-German. For translation, the team used beam search with a beam size of 21.
