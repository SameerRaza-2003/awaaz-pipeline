# Strengthening the AI contribution: work done so far

Status as of 29 December 2026: **all training experiments have run**; final results and decisions are in section 3a. This answers review comment 10 (*"most of the AI work involves
integration of off the shelf models and tool calling … more technical depth and experimental analysis
is required"*). It also prepares answers to comments 2, 12, 13, 14, 15, 16 and 17.

---

## 1. The idea in one paragraph

Before this work, Awaaz trained nothing. Every AI decision was one of three things:

- a hosted LLM (deepseek-v4-flash on OpenRouter),
- a fixed embedding model with a hand-set threshold,
- regex rules.

The evaluation sets were tiny and generated from templates.

The new contribution is **AwaazBench**, a new trilingual (English / Roman Urdu / Urdu) dataset of
harassment reports with exact identifier labels. On top of it, **four models are trained locally** on
an RTX 5070 Ti and compared against the current system and against hosted LLMs:

| # | Model | Replaces / adds | Review comments it answers |
|---|---|---|---|
| 1 | **Identifier tagger** (XLM-R token classification) | regex scanner + hosted "extract identifiers" call | 10, 2, 12, 15, 17 |
| 2 | **Local anonymising rewriter** (Qwen3-4B + LoRA, v3) | hosted Drafting Agent for the public text | 10, 2, 14, 15 |
| 3 | **Report classifier** (multi-task XLM-R: harassment type + urgency) | LLM-only type, which is "other" whenever the LLM is unavailable | 10, 16 |
| 4 | **Learned matching + duplicate detection** (fine-tuned encoder + reranker) | cosine similarity with a threshold tuned on 6 cases | 10, 13, 15 |

There is no public PII or de-identification dataset for Roman Urdu or code-mixed Urdu, so the
dataset is a contribution in its own right.

---

## 2. The dataset: AwaazBench

### 2.1 What one record looks like

```json
{
  "id": "train-00034", "split": "train", "source": "synthetic", "lang": "roman_ur",
  "text": "meri dost k stepfather Shoaib Rana ne us k sath ... wo H# 57-A, G-9 me rehti h ...",
  "spans": [{"start": 23, "end": 34, "label": "PERSON", "text": "Shoaib Rana"},
            {"start": 70, "end": 82, "label": "ADDRESS", "text": "H# 57-A, G-9"}],
  "harassment_type": "domestic", "urgency": "past",
  "summary": "A young woman in Islamabad has reported that her stepfather ... (English, no identifiers)",
  "meta": {"model": "deepseek/deepseek-v4.1-flash", "city": "Islamabad", "given_entities": [...], ...}
}
```

**12 span labels:** PERSON, ORG, LOCATION (named place below city level), ADDRESS, PHONE, CNIC, EMAIL,
HANDLE, VEHICLE, ID_NUMBER, DATE, and **QUASI_ID**. A QUASI_ID is an indirect identifier, such as
*"the only female engineer on the third floor"*. Most PII work ignores these, yet in a small office
they reveal who the survivor is.

**City, province and country names are deliberately not tagged.** The product allows the public summary
to name the city (see `GENERIC_PLACE_WORDS` in `backend/app/tools/pii.py`), so the labels follow the
product's own privacy policy.

**Document labels:**

- `harassment_type`: the 7 classes already in `backend/app/agents/schemas.py`
- `urgency`: past / ongoing / immediate
- `lang`: en / roman_ur / ur / mixed. This is measured from the text, not taken from what the
  generator was asked for.

### 2.2 How the synthetic part is generated (`ml/awaazbench/generate.py`)

Each record follows the same steps:

1. **Scenario sampling** (`scenarios.py`). A deterministic random seed per (split, index) picks the
   harassment type, urgency, language, register (formal complaint / WhatsApp style / distressed /
   ...), narrator (survivor / sister / friend / mother / colleague), harasser role, city, length, and
   **which identifier values must appear**. The values come from `pools.py`. The same index always
   gives the same scenario, so runs are reproducible and resumable.
2. **Generation.** An LLM writes the narrative with every identifier wrapped in inline markup
   `[[PERSON|Imran Sheikh]]`, plus a gold English public summary with no identifiers.
3. **Parsing** (`markup.py`). The markup is stripped to give **exact character offsets**. Labels
   never depend on searching for strings afterwards.
4. **Annotation pass.** A second LLM call re-reads the tagged narrative and adds tags that were
   missed. QUASI_ID tags were the ones most often missed. The additions are kept **only if every
   character outside the tags is unchanged**; otherwise they are thrown away. In the pilot this pass
   added missing spans to about 1 in 4 records.
5. **Propagation.** Repeat mentions are tagged too ("Imran Sheikh … later Imran …"). Honorifics such as
   Miss, Dr and Sahab are excluded, so "Miss" never becomes a name on its own.
6. **Quality gates** (`validate.py`). A record is rejected (and the reason logged) if any of these hold:
   - the script is wrong (Urdu requested, Latin produced, or the reverse);
   - a value is written twice in a row ("Awais Khan Awais Khan"), a bug found in the pilot;
   - a required identifier is missing, or its value was changed;
   - a phone, email, CNIC or handle appears **untagged**;
   - **the summary leaks any identifier**. This check matches names fuzzily and checks the Latin
     original of names written in Urdu script.

   Every attempt is retried up to 3 times. Between attempts the generator model rotates, so one
   failing model does not block a record.

### 2.3 Keeping the test set independent (review comment 13)

There are no human annotators yet, so independence is enforced in four ways:

1. **Different model families.**
   - Train and dev are written by deepseek-v4.1-flash, llama-4-scout and mistral-small-3.2.
   - Test and adversarial are written by gemini-3.1-flash-lite and claude-haiku-5.5.

   A model trained on one family's writing style is tested on another's.
2. **Disjoint identifier pools.** Every name, area, landmark and organisation is assigned by a stable
   hash to the train side (about 80%) or the test side (about 20%). No test-set name ever appears in
   training. A unit test checks this.
3. **Near-duplicate removal** (`finalize.py`). Any dev or test record with cosine ≥ 0.90 to a training
   record is dropped.
4. **Dev is used for every choice; test is scored once at the end.** Choices include the best epoch,
   thresholds and model selection. This fixes the "tuned and tested on the same 6 cases" criticism
   directly.

A human-written test set can be added later as one more split, without changing any code.

### 2.4 Choosing the generator models (an experiment in itself)

Each candidate model got a 16-record pilot, measured by single-attempt acceptance through the quality
gates:

| Model | Acceptance | Decision |
|---|---|---|
| deepseek-v4.1-flash | 85% | train |
| llama-4-scout | 63% | train |
| mistral-small-3.2 | 56% | train |
| glm-5.3-flash | 50% (and 10× the cost, because it reasons) | dropped |
| qwen3.7-flash | 30% | dropped |
| gpt-5-nano | 0% (its reasoning used up the output budget) | dropped |

### 2.5 Real data

| Source | What it is | How it is used |
|---|---|---|
| **SafeCity** (Karlekar & Bansal, EMNLP 2018) | 9,892 real crowd-sourced harassment stories from South Asia | Classifier training and a **real-text test set**. Harassment type is mapped from the key-element annotations of Liu et al. (2019), giving 3,673 labelled real stories |
| **SafeCity-seeded** | The same real stories, rewritten by an LLM with injected identifiers (exact tags), some translated into Roman Urdu / Urdu | Tagger training on real narrative structure. Seeds from SafeCity's *test* split go only into our test split. This is the "surrogate" method used in clinical de-identification |
| **Urdu NER corpora** (IJCNLP-08, UNER, MK-PUCIT, Jahangir) | 17,288 real Urdu news sentences with PERSON / ORG / LOCATION | Extra tagger training for Urdu script. Their LOCATION tags include cities, which we do not tag, so those tokens are **ignored by the loss** (partial-label training). **Jahangir is held out** as a real-text Urdu test set |
| **Roman Urdu sentences** (20k) | Real Roman Urdu text | Downloaded; reserved for domain-adaptive pre-training (optional ablation) |

The raw third-party data and anything derived from it are **not committed**. SafeCity asks users not
to redistribute it. `ml/scripts/download_real_data.py` and `python -m awaazbench.real` rebuild it.

### 2.6 Final size (after `finalize.py`)

| Split | Synthetic | SafeCity-seeded | Total | Identifier spans |
|---|---|---|---|---|
| train | 6,973 | 1,962 | **8,935** | 48,341 |
| dev | 498 | 259 | **757** | 4,034 |
| test | 837 | 438 | **1,275** | 5,738 |
| adversarial | 277 | – | **277** | 1,518 |
| duplicate pairs (train / dev / test) | 1,488 / 299 / 500 base reports, each with a same-event account and a near-miss | | | |

Language mix of the test split:

| | English | Roman Urdu | Urdu script | Mixed |
|---|---|---|---|---|
| synthetic test | 242 | 348 | 176 | 71 |
| seeded test | 177 | 162 | 76 | 23 |

The near-duplicate filter (cosine ≥ 0.90) removed 13–19% of each eval split:

| dev | seeded dev | test | seeded test | adversarial |
|---|---|---|---|---|
| 54 | 20 | 122 | 36 | 65 |

The filter is strict. Multilingual MiniLM also gives high similarity to reports that only share a topic
(two different "rickshaw driver in Lahore" stories), so the eval splits lean towards the harder cases.

Acceptance per attempt through the quality gates, over the whole run:

| Generator | Acceptance |
|---|---|
| deepseek | 81% |
| gemini | 80% |
| mistral | 44% |
| claude | 37% |
| llama | 32% (mostly rate limits) |

Every rejection and its reason is in `stats.json`. The whole dataset cost about **$13** of OpenRouter
credit to generate.

**What is committed:** the synthetic splits, the duplicate pairs and `stats.json` are in git
(`ml/data/awaazbench/`, 26 MB). The SafeCity-seeded files contain SafeCity text and are rebuilt
locally instead.

---

## 3. The models and how each one is evaluated

### 3.1 Identifier tagger (`ml/awaazbench/tagger.py`)

- **What it does.** Token classification over subwords with BIO tags (12 labels → 25 classes).
  Character spans are aligned to subword offsets. Long texts use 512-token windows with a 128-token
  stride.
- **Models compared:** XLM-RoBERTa base and large, mDeBERTa-v3, MuRIL (pre-trained on Indian
  languages, including Urdu) and mBERT.
- **Two kinds of metric** (`metrics.py`):
  - *strict* entity precision / recall / F1: the label and both boundaries must match;
  - *privacy* metrics, which ignore the label. A gold identifier counts as **protected** if predicted
    spans cover at least 80% of its characters. The **leak rate** is the share not protected. **F2**
    is also reported, because a leaked name hurts a survivor far more than an over-redacted word does.
- **Ablations** (all in `scripts/run_experiments.sh`):
  - which data sources are used;
  - learning curve (500 / 1k / 2.5k / 5k records);
  - cross-lingual transfer (train on English only, test on Roman Urdu and Urdu);
  - 3 seeds, for reliability.
- **Baselines** (`baselines.py`):
  - the **production regex scanner** exactly as it ships (loaded from `backend/app/tools/pii.py`);
  - the scanner given the survivor's own names: the *best case* for today's pipeline;
  - zero-shot hosted LLMs: deepseek-v4-flash (the production model) and gpt-4.1-mini (a family used
    nowhere in data generation, so the comparison is fair).
- **Baseline results on the final test split** (1,275 records):

  | Method | Strict F1 | Privacy recall | Leak rate | Docs fully protected | Time per doc | Cost |
  |---|---|---|---|---|---|---|
  | Production regex scanner | 0.241 | 0.149 | **85.1%** | 2.5% | 0.5 ms | free |
  | Regex + the survivor's own names (best case today) | 0.372 | 0.673 | **32.7%** | 20.6% | 1.2 ms | free |
  | deepseek-v4-flash zero-shot (production model) | 0.860 | 0.885 | 11.5% | 61.6% | ~37 ms of API time\* | $0.06 |
  | gpt-4.1-mini zero-shot | 0.818 | 0.881 | 11.8% | – | ~62 ms of API time\* | $0.34 |

  \*Wall-clock time divided by documents with 32 requests in parallel. A single request takes seconds.

  On the adversarial split the hosted LLMs reach 0.891 privacy recall. The regex scanner stays at 0.147.

  The **hosted LLM is a strong baseline**. The tagger's goal is to match or beat it while running
  locally in milliseconds, with no case text leaving the machine.

- **First tagger result** (xlm-roberta-base, all sources, 5 epochs):

  | Epoch | Dev privacy recall | Dev strict F1 |
  |---|---|---|
  | 1 | 0.879 | 0.794 |
  | 2 | 0.908 | 0.797 |
  | 3 | 0.912 | 0.816 |
  | 4 | 0.919 | 0.803 |
  | 5 | 0.912 | 0.808 |

  | Test set | Strict F1 | Privacy recall | Leak rate |
  |---|---|---|---|
  | **Test** | 0.812 | **0.920** | **8.0%** (deepseek zero-shot: 11.5%) |
  | Adversarial | 0.783 | 0.908 | 9.2% (deepseek: 0.891 recall) |
  | Real Urdu news, held out (PERSON / ORG) | 0.509 | 0.664 | 33.6% |

  The local tagger **leaks fewer identifiers than the hosted production model**, without the case
  leaving the machine. Its strict F1 is lower because some of its boundaries are slightly off even
  when the identifier is covered. Seeds, other models and ablations are still running.

- **XLM-R large against base.** Large reaches 0.920 privacy recall on test, the same as base, and 0.915
  against base's 0.908 on adversarial. It is about 3× slower to run (3.2 against 1.1 ms/doc) and to
  train (33 against 12 minutes). **The base model is enough.**

- **Post-processing ablation** (`postprocess.py`, `scripts/eval_postprocess.py`). Raw subword decoding
  makes three kinds of error:
  - spans that start inside a word ("logistic|s company");
  - empty fragments ("s", "was");
  - generic descriptions tagged as names ("private steel company").

  The post-processing snaps spans to whole words, drops fragments, and drops ORG / LOCATION / PERSON
  spans made only of generic words. Results on xlmr-base:

  | | Strict F1 | Privacy recall | Clean-summary hold rate |
  |---|---|---|---|
  | test, raw | 0.812 | 0.920 | 34.8% |
  | **test, post-processed** | **0.871** | **0.922** | **26.9%** |
  | adversarial, raw | 0.784 | 0.908 | 43.3% |
  | **adversarial, post-processed** | **0.851** | **0.911** | **30.3%** |

  With post-processing the tagger now **also beats deepseek on strict F1** (0.871 against 0.860). It is on
  by default in the ML server.

- **The "clean-summary hold rate" is an important honest finding.** It is the share of the dataset's own
  gold public summaries that the tagger would flag. Every flag puts a summary on hold in the product.
  Looking at the flags, they are of two kinds:
  - real false alarms on generic wording; post-processing removes most of these;
  - flags on phrases such as *"the only woman in her specific department"*. **These really are
    quasi-identifiers that the generator's own leak check missed**, because that check only catches
    near-copies of tagged narrative phrases, not paraphrases.

  So the tagger finds real gaps in the dataset's gold summaries. The human check (below) measures how
  many of the remaining flags are true. The gold summaries also train the rewriter, so this limitation
  is reported with the rewriter results.

- **End-to-end check through the real backend** (ML server on the **CPU**, `PII_BACKEND=tagger`):
  - **Local extraction** from a Roman Urdu record found the name, the company and the phone number.
  - **A leaky summary** ("her boss Kamran at Kohsar Logistics …") passed the regex scanner as *clean*.
    The tagger blocked it.
  - **A quasi-identifier** ("the only female dispatcher on the night shift") also passed regex. The
    tagger blocked it too.
  - **Speed:** about **10 ms per report on the CPU** once loaded. A hosted LLM call takes seconds. This
    is evidence for comment 16.

### 3.2 Local rewriter (`ml/awaazbench/rewriter.py`)

- **Task:** report in any of the three languages → English public summary with no identifiers.
- **Model:** Qwen3-4B-Instruct with LoRA (rank 16, all attention and MLP projections). The loss covers
  only the summary tokens. A QLoRA 4-bit option allows 8B models.
- **Fair comparison.** The prompt is the *PUBLIC DESCRIPTION* section of the production drafting
  prompt, so hosted models get exactly the rules the product uses.
- **Systems compared:** hosted deepseek-v4-flash, hosted gpt-4.1-mini, Qwen3-4B with no fine-tuning,
  and Qwen3-4B fine-tuned.
- **Metrics:**
  - identifier leak rate, overall, per label and per language;
  - share of outputs with any leak;
  - ROUGE-L and BERTScore against the gold summary;
  - seconds per document and cost.
- **Why it matters for comment 2.** With the local rewriter, the case narrative is never sent to a
  hosted model to write the public text.

### 3.3 Report classifier (`ml/awaazbench/classifier.py`)

- **What it does.** One XLM-R encoder with two heads: harassment type (7) and urgency (3). A missing
  label is masked for its head. SafeCity has no urgency label; seeded records have an *assumed*
  urgency, so it is never used.
- **Baselines:** character n-gram TF-IDF + logistic regression (strong on Roman Urdu spelling), and
  single-task models.
- **Ablations:**
  - without the real SafeCity data;
  - with *only* the real data, to test whether synthetic data helps on real text.
- **Test sets:** synthetic test, seeded test, **SafeCity real test** (632 labelled real stories) and
  adversarial.
- **Latency.** Reported on CPU and GPU, to argue comment 16: a millisecond-level local model can sit
  in the time-critical path; a multi-second LLM call should not.
- **First number (TF-IDF baseline on real SafeCity test):** accuracy 0.877, macro-F1 0.684 for type.

### 3.4 Matching and duplicates (`ml/awaazbench/communities.py`, `matching.py`, `dupes.py`)

- **New community catalogue:** 40 invented Pakistani support groups. Each has a free-text description
  (what the matcher sees) plus structured facts (types, regions, services).
- **Graded relevance from those facts:**
  - 2 = the right type and the case's city, province or national coverage;
  - 1 = a generalist, or global coverage only;
  - 0 = otherwise.

  The model only sees the summary text, so it has to *infer* the type and region.
- **Matching metrics:**
  - nDCG@5, MRR, Recall@5, P@1;
  - selection precision / recall / F1 using the backend's own rule (threshold + margin + top-k),
    with the threshold tuned on dev only;
  - the production setting (bge-m3, threshold 0.50, untuned), reported separately.
- **Matching methods compared:**
  - hash embedder (the production offline fallback);
  - BM25;
  - bge-m3 (production), MiniLM and e5, all zero-shot;
  - **fine-tuned e5 and MiniLM** (contrastive loss with hard negatives);
  - cross-encoder rerankers, zero-shot and fine-tuned.
- **Duplicates.** An LLM writes, for each base report:
  - the *same incident* told by another person (possibly in another language);
  - a *near miss*: a different incident with the same type, city and setting.

  These are the hard cases that a fixed similarity threshold gets wrong. Metrics: ROC-AUC, PR-AUC,
  F1 at a threshold tuned on dev, and **the false-link rate on near misses**. The production threshold
  of 0.84 is also reported.
- **First number (pilot, hash fallback):** nDCG@5 0.31.

---

## 3a. Final results and the decisions taken from them

All experiments have now run. Every number comes from `ml/results/*/*.json`, and the full tables are in
[`ml/results/REPORT.md`](../ml/results/REPORT.md). Test is the 1,275-record test split: synthetic test
plus SafeCity-seeded test. Dev was used for every choice.

### Headline

| Task | Before (what Awaaz used) | Best hosted LLM | **Ours (local)** |
|---|---|---|---|
| Identifier detection: leak rate on test | regex **85.1%** | deepseek 11.5% | **XLM-R tagger 7.8%** (MuRIL 6.2–8.2%) |
| Identifier detection: strict F1 | 0.241 | 0.860 | **0.871** |
| Harassment type on **real** SafeCity stories: macro-F1 | LLM only ("other" when the LLM is down) | – | **0.801** (TF-IDF 0.683) |
| Community matching, nDCG@5 | bge-m3 0.422 | – | **0.811**; 0.850 with reranker |
| Matching on communities **never seen in training**, nDCG@5 | bge-m3 0.757 | – | **0.954** |
| Duplicate detection: ROC-AUC / near-miss false links | bge-m3 0.935 / 14.2% | – | **0.983 / 8.4%** |
| Public summary: share of identifiers leaked | – | deepseek 15.5% | **LoRA v3 1.7%** |
| Public summary: faithfulness (judge, 1–5) | – | deepseek **3.32** | LoRA v3 2.92 |

The local models win on every privacy and routing measure. The one place they lose is the
faithfulness of the summary, where the hosted model is better (see 3a.4).

### 3a.1 Identifier tagger

- **Main model: XLM-R base + post-processing.** Test strict F1 0.871, privacy recall 0.922. On the
  adversarial split, privacy recall is 0.911 against deepseek's 0.891.
- **Reliability.** Over 3 seeds, raw XLM-R scores strict F1 0.809 ± 0.003 and privacy recall
  0.921 ± 0.001.
- **Model comparison** (raw output, test):

  | Model | Strict F1 | Privacy recall | Real Urdu news F1 | ms/doc |
  |---|---|---|---|---|
  | XLM-R base | 0.812 | 0.920 | 0.509 | 1.1 |
  | XLM-R large | 0.815 | 0.920 | 0.512 | 3.2 |
  | mBERT | 0.865 | 0.936 | 0.542 | 1.3 |
  | MuRIL (3 seeds) | 0.868 (0.836–0.885) | 0.930 (0.918–0.938) | 0.595 | 1.1 |
  | mDeBERTa-v3 | did not train (collapsed to 0 in bf16 and in fp32) | | | |

- **Decision: XLM-R + post-processing stays the default.**
  - MuRIL has the best raw numbers and is clearly best on real Urdu news.
  - But post-processing *hurts* MuRIL: F1 0.885 → 0.877, recall 0.938 → 0.925. Its word-piece
    boundaries are already clean.
  - Raw MuRIL holds back 36.8% of clean summaries, against 26.9% for XLM-R + post-processing.
  - MuRIL also varies a lot between seeds (F1 0.836–0.885, against ±0.003 for XLM-R).
  - MuRIL is kept as an option (`AWAAZ_TAGGER=models/tagger-muril-base-seed1/final`) for deployments
    with mostly Urdu-script text.
- **Large is not worth it:** XLM-R large has the same recall and is 3× slower.
- **Ablations:**
  - **Learning curve.** Privacy recall is already 0.912 with 500 records and 0.920 with 8,935. Strict F1
    keeps rising (0.761 → 0.812). More data mostly buys cleaner boundaries, not more coverage.
  - **Data sources.**
    - Without the synthetic data, recall drops to 0.903.
    - Synthetic data alone matches the full mix on test (0.922), but its recall on real Urdu news is
      lower (0.600 against 0.664).
    - The real Urdu NER corpora matter for real text: without them, real-news recall is 0.584. That is
      the reason for mixing sources.
  - **Cross-lingual transfer.** Trained on English only, recall is 0.928 on English but **0.788 on Roman
    Urdu and 0.613 on Urdu script**. Trained without Urdu script, recall on Urdu script is 0.897. This
    shows that the trilingual data is what makes Urdu work.
- **Weakest labels:** QUASI_ID (F1 0.49, though 81% of them are still covered), ID_NUMBER (0.57) and
  VEHICLE (0.63). Indirect identifiers are the hard, open part of the problem.

### 3a.2 Report classifier

| Run | Type macro-F1 (synthetic) | Type macro-F1 (**real SafeCity**) | Urgency macro-F1 | Recall of "immediate" |
|---|---|---|---|---|
| TF-IDF + logistic regression | 0.946 | 0.683 | 0.898 | 0.961 |
| **Multi-task XLM-R** (3 seeds) | **0.972 ± 0.006** | **0.793 ± 0.010** | **0.938** | **0.995** |
| Type only | 0.975 | 0.825 | – | – |
| Urgency only | – | – | 0.935 | 0.992 |
| Without real data | 0.967 | 0.661 | 0.948 | 0.992 |
| Real data only | 0.322 | 0.799 | – | – |

- The trained model beats TF-IDF on every test set. The gain is largest on **real** stories
  (+0.11 macro-F1).
- **Real data matters.** Without the SafeCity training stories, real-test macro-F1 falls from 0.80 to
  0.66. Real data alone does not transfer to the synthetic test either (0.32). The mix is needed.
- **Honest negative result: multi-task does not beat single-task.** Type-only is slightly better on
  real data (0.825 against 0.801). The multi-task model is kept because one forward pass gives both
  answers, which halves the latency (about 100 ms on the CPU instead of about 200 ms).
- **Urgency:** almost no case in immediate danger is missed (recall 0.99–1.0). That matters most for
  comment 16.
- mDeBERTa collapsed here too, so it is reported as not trainable in our setup.

### 3a.3 Matching and duplicates

- **Fine-tuning is the big win.**
  - Fine-tuned e5: nDCG@5 0.811, against 0.422 for the production bge-m3.
  - Selection F1 at the dev-tuned threshold: 0.756, against 0.341.
  - Adding the fine-tuned reranker raises selection F1 to **0.936**.
- **The zero-shot bge reranker made things worse** (nDCG@5 0.509). A general reranker has never seen
  "which support group serves this case".
- **Check for overfitting to our own labelling rule.** Relevance labels come from a fixed rule over the
  same 40 communities, so a fine-tuned model could just memorise those 40. To test this, the model was
  retrained **without 10 communities** and scored on those 10 only (`--holdout`):
  - fine-tuned e5: nDCG@5 **0.954**, against 0.757 for bge-m3 and 0.673 for BM25;
  - selection F1: **0.821**, against 0.459 for bge-m3.

  The model learnt how case descriptions relate to community descriptions, not a list of names. A new
  community can join without retraining.
- **On unseen communities the reranker adds nothing** (0.817 against 0.821). Its in-distribution gain
  partly comes from learning the known communities. **Decision:** the fine-tuned bi-encoder is the
  default, and the reranker stays optional (`MATCHING_RERANK`).
- **Duplicates.** Fine-tuned e5 has ROC-AUC 0.983 against 0.935. It finds 96.6% of true duplicates, and
  its false links on near-miss incidents fall from 14.2% to 8.4%. At its production threshold of 0.84,
  bge-m3 falsely links 24.6% of near misses.

### 3a.4 Rewriter: three versions, and why

| System | Identifiers leaked | Summaries with any leak | Adversarial summaries with leak | **Invented city** | Judge faithfulness (1–5) | s/doc | Cost |
|---|---|---|---|---|---|---|---|
| deepseek-v4-flash (hosted, production) | 15.5% | 46.8% | 47.6% | 20.2% | **3.32** | 0.05\* | $0.07 |
| gpt-4.1-mini (hosted) | 15.0% | 44.9% | 45.5% | 38.2% | 3.22 | 0.07\* | $0.41 |
| Qwen3-4B, no fine-tuning | 25.9% | 62.4% | 63.5% | 44.1% | 2.88 | 0.33 | free |
| LoRA v1 | 1.6% | 6.4% | 6.9% | 63.2% | 2.81 | 0.28 | free |
| LoRA v2 (bad targets dropped) | 1.7% | 6.9% | 4.3% | 60.8% | 2.81 | 0.28 | free |
| **LoRA v3 (bad targets repaired)** | **1.7%** | **6.6%** | **5.4%** | **21.5%** | 2.92 | 0.28 | free |

\*Hosted time is wall-clock divided by documents, with requests in parallel.

- **What fine-tuning bought.**
  - Leaked identifiers fall from 15.5% (the production model) to 1.7%.
  - Summaries containing any leak fall from 47% to under 7%.
  - Hosted models mostly leak exact locations (56–59% of LOCATION spans) and dates (30–49%). The
    fine-tuned model has learnt to generalise both (3% and 1%).
- **The hallucination found by the judge, and how it was fixed.**
  - v1 wrote a city the report never mentions in 63% of summaries.
  - The cause was **our data**. The generator knew each scenario's city and wrote it into about half
    the gold summaries, even when the narrative never said it.
  - **v2 dropped those targets.** It did not help (61%): every remaining target named a city, so the
    model learnt that summaries always contain one.
  - **v3 repaired the targets instead**, by removing the unsupported city (`validate.strip_cities`).
    Invented cities fell to 21.5%, the same level as deepseek (20.2%). Faithfulness rose to the best
    local score.
  - The lesson is about data, not the model: *removing* bad examples can also remove all examples of
    the correct behaviour.
- **What is still worse: faithfulness.** The external judge (claude-haiku, the same 150 reports for
  every system) rates the hosted model more faithful: 3.32 against 2.92. The 4B model sometimes:
  - gets a role wrong ("student" for a research assistant);
  - drops a detail;
  - softens or strengthens an act ("touched" for "tried to touch").
- **Honest reading of the judge.** Its "missing facts" and "identifying details" flags fire on about
  95–100% of summaries for *every* system, because it lists every omitted detail. Only the 1–5
  faithfulness score separates the systems.
- **ROUGE / BERTScore warning.** The reference summaries themselves contained the invented cities, so
  reference-based scores favour a model that imitates them. That is why the judge and the
  invented-city rate are reported next to ROUGE / BERTScore.
- **Decision.**
  - **LoRA v3 is the local rewriter** (`DRAFTING_BACKEND=local`). It is the option when the narrative
    must not leave the machine (comment 2).
  - The tagger gate still checks its output before anything is published.
  - The hosted drafter stays the default for now, because it is more faithful. The survivor reviews
    every draft in either case.
  - A larger local model (8B QLoRA) is the obvious next step to close the faithfulness gap.

### 3a.5 Production hardening: what changed before merging

The question here was whether the models work as deployed, not only on the benchmark. Each check below
found something; each fix is measured.

- **The privacy gate, measured end to end.** The production gate was replayed on the hosted
  rewriters' 2,550 real test drafts (`scripts/eval_narrative_extraction.py`). About 46% of those drafts
  leak something, according to the gold spans.

  | Gate | Leaking drafts caught (deepseek / gpt-4.1-mini) | Clean drafts flagged |
  |---|---|---|
  | Regex scanner only (production before this work) | **0.7% / 0.7%** | 0% |
  | Scanner given the gold identifiers (ceiling for any extractor) | 80.2% / 85.2% | 33% |
  | Scanner given the tagger's identifiers | 75.7% / 81.9% | 32% |
  | **Full gate: scanner(tagger) + tagger on the draft** | **88.4% / 94.2%** | 62–67% |

  - The old regex gate was **effectively blind to leaks** in free-text summaries; only the LLM review
    behind it did any work.
  - Tagger extraction is close to the ceiling. The remaining misses belong to the scanner's matching,
    not to the extractor.
  - Many "clean" drafts that get flagged in fact name a real area or landmark (Gulshan-e-Iqbal, F-7,
    Hafeez Centre) or a phrase such as "the only female engineer on the third floor". The gold leak
    check misses these. So the false-flag rate overstates the real cost. A flag sends the draft back for
    a rewrite; it never publishes.
- **A recall-biased tagger threshold was tested and not adopted** (`scripts/tune_tagger_threshold.py`).
  - At P(O) ≥ 0.9, recall on real Urdu news rises from 0.714 to 0.814.
  - But false holds on clean summaries double (27% → 56%).
  - Used only for narrative extraction, it gains +0.7 points of catch for +4 points of false flags.
  - Argmax stays. The threshold remains available (`decision.json` beside the model) for deployments
    that want maximum recall.
- **Post-processing, two more precision rules** (generic contact words such as "phone number" or
  "social media account"; job roles tagged as names, such as "the director"):
  - false holds 26.9% → **24.0%** on test (adversarial 30.3% → 27.4%);
  - privacy recall 0.922 → 0.921 (adversarial 0.911 → 0.909).
- **One embedder cannot serve both matching and duplicates.**

  | Encoder | Matching nDCG@5 | Duplicates ROC-AUC |
  |---|---|---|
  | Matching model | 0.811 | 0.820 |
  | Duplicate model | 0.456 | 0.983 |
  | Trained jointly on both | 0.813 | 0.919 |

  The server was configured with one embedder for both jobs, which would have made duplicate detection
  *worse than the old bge-m3* (0.935). The server now runs two encoders (`embedder` and
  `dup_embedder`), and duplicate linking asks for `kind="duplicate"`.
- **Thresholds.** The backend defaults were placeholders. They now use the dev-tuned values:
  - matching 0.55;
  - reranker 0.72;
  - duplicates 0.61;
  - classifier confidence **0.90**, chosen on *real* SafeCity dev stories
    (`scripts/calibrate_classifier.py`). Fill-in accuracy is 93.6% at 94% coverage on dev, and
    **94.5% at 95.4% coverage on real test**, against 92.3% with no threshold. The model is
    over-confident, so 0.5 filtered almost nothing.
- **Bugs found by running the real server** (`HF_HUB_OFFLINE=1`, all six models):
  - **Lazy loading.** The first rewrite took 26 s, past the backend's 20 s timeout, so the first
    request after every restart fell back. Models now load at startup (first rewrite 6 s).
  - **Rerank scale mismatch.** The server returned raw logits while the backend half-converted them to
    probabilities, which put scores on mixed scales. It now returns probabilities, the scale the
    threshold was tuned on.
  - **The classifier downloaded the full pretrained XLM-R at every start,** only to overwrite it. It
    now builds the encoder from a saved config, so it starts offline.
- **Agents on a local LLM** (`evals/run_model_eval.py --quick`, Qwen3-14B Q5 via Ollama against
  deepseek-v4-flash):

  | | Tool calls | Privacy cases | Intake dialogues | Median step latency |
  |---|---|---|---|---|
  | deepseek-v4-flash | 9 / 9 | 5 / 5 | 2–3 / 3 | 3.1 s |
  | Qwen3-14B local | 6 / 9 (**location and alert agents fail**) | 4 / 5 | 3 / 3 | 39 s |

  **Decision:** agents stay hosted by default. `LOCAL_LLM_AGENTS` can never route the two emergency
  agents locally (`llm.HOSTED_ONLY`, tested). Intake is the only agent with a local result good enough
  to try. Both sets of numbers come from a 3-dialogue quick run, so they are indicative only.

---

## 3b. How the training works

Every model is trained on the RTX 5070 Ti (16 GB) from the `ml/` folder. All four follow one recipe:

1. Start from a pre-trained open model.
2. Fine-tune it on the AwaazBench training data.
3. Use **dev** to choose the best epoch or threshold.
4. Score the frozen **test** split once, at the end.

### Identifier tagger (`xlm-roberta-base`, the main run)

**The task.** For each subword, predict whether it starts an identifier, is inside one, or is outside
any. This is BIO tagging. With 12 labels that gives 25 classes: `O`, `B-PERSON`, `I-PERSON`,
`B-PHONE`, and so on.

**Step 1: character spans to token labels.** The dataset stores exact character offsets, e.g.
"Imran Sheikh" at characters 23–35. The XLM-R tokenizer splits text into subwords and reports each
subword's character range.

- A subword that overlaps the start of a span gets `B-`; the rest of the span gets `I-`.
- Everything else gets `O`.
- Special tokens get `-100`, which the loss ignores.

```
text:    mera boss  Imran   Sheikh  ne   0300-1234567  se call ki
tokens:  ▁mera ▁boss ▁Imran ▁She ikh ▁ne ▁0300 -12 34567 ▁se ...
labels:  O     O     B-PER  I-PER I-PER O  B-PHONE I-PH I-PH  O
```

**Step 2: training data** (24,574 examples).

- **8,935 AwaazBench reports**: 6,973 fully synthetic and 1,962 real SafeCity stories with inserted
  identifiers.
- **15,639 real Urdu news sentences** (IJCNLP-08, UNER, MK-PUCIT). They teach the model to recognise
  Urdu-script names.
  - Those corpora tag cities as LOCATION, which our scheme does not, so the loss **ignores** their
    location tokens (label `-100`). Only their PERSON and ORG labels are learnt. This is partial-label
    training.
  - The Jahangir corpus is held out completely, as a real Urdu test.

**Step 3: long texts.** XLM-R reads at most 512 tokens at a time. Longer reports are cut into
overlapping 512-token windows that share 128 tokens. When predictions are merged back into one
document, the first window wins in the overlap.

**Step 4: the model.** `xlm-roberta-base` has 270M parameters and was pre-trained on 100 languages,
including Urdu. A linear layer on top maps each token's vector to scores for the 25 labels. **All**
weights are fine-tuned, not only the new layer.

**Step 5: settings.**

| Setting | Value |
|---|---|
| Loss | cross-entropy per token |
| Optimiser | AdamW: learning rate 3e-5 (base) / 1.5e-5 (large), weight decay 0.01 |
| Schedule | linear warm-up over the first 10% of steps, then linear decay |
| Batch | 16 windows |
| Epochs | 5 (about 7,690 steps) |
| Precision | bf16 |
| Speed | about 13–14 steps/s, about 9 minutes of pure training |
| Total run time | about 20 minutes, most of the extra being tokenisation of the 24.5k examples |
| Seed | 42; the main configuration is repeated with seeds 1 and 2 to measure variance |

**Step 6: watching dev.** After every epoch a callback:

1. runs the model on the 757 **dev** records;
2. merges token predictions back into character spans;
3. scores them with the same metrics used for test.

The tagger keeps the **final** epoch: the number of epochs (5) is fixed in advance, and every tagger
run uses the same rule. The dev curve is recorded to show training has converged, and it is the only
data used to compare settings. Test is never used for any choice.

**Step 7: the final test, done once.** After training, the model is scored on:

- the test split (837 synthetic + 438 seeded);
- the adversarial split (277);
- the held-out real Urdu news (Jahangir, PERSON and ORG only);
- GPU time per document.

Results are also broken down by language and by source.

**Step 8: the other tagger runs.** Each is the same script with one setting changed:

- other base models: XLM-R large, mDeBERTa-v3, MuRIL, mBERT;
- two more seeds;
- training-source ablations: synthetic only, without Urdu NER, without synthetic;
- learning curve: 500, 1k, 2.5k and 5k training records;
- cross-lingual: train on English only and test on Roman Urdu and Urdu; train without Urdu script.

### Report classifier

- **Model.** One XLM-R encoder. Its token vectors are **averaged** into one vector for the report.
  Two heads sit on top: harassment type (7 classes) and urgency (3).
- **Loss.** The sum of the two heads' cross-entropy losses.
  - A head's loss is skipped (`-100`) when the record has no label for it. Real SafeCity stories have
    no urgency label, and seeded stories only have an assumed one, so neither trains the urgency head.
  - **Class weights** (the inverse square root of class frequency) stop SafeCity's many street and
    transport stories from dominating.
- **Settings.** 4 epochs, learning rate 3e-5, batch 16, gradient clipping at 1.0. The epoch with the
  best mean dev macro-F1 is kept.
- **Comparisons.** TF-IDF on character 2–5-grams with logistic regression, single-task models, a model
  trained without the real data, and a model trained on real data only.

### Matching and duplicate detection

- **Bi-encoder** (`multilingual-e5-base`, and MiniLM).
  - Each training example is a case summary, a community it should match (relevance 2), and a
    community it should not (relevance 0).
  - The loss is **MultipleNegativesRankingLoss**. It pulls the summary towards the right community and
    pushes it away from the wrong one and from every other community in the batch.
  - 2 epochs, learning rate 2e-5, batch 32.
- **Duplicates.** The same method. The anchor is a report summary, the positive is the same incident
  told by someone else, and the hard negative is the near-miss incident.
- **Cross-encoder reranker.** Reads the summary and a community description together. It is trained to
  predict relevance ÷ 2 (0, 0.5 or 1) with binary cross-entropy, and it rescores the bi-encoder's
  top 10.
- **Thresholds.** Always tuned on dev, then applied unchanged to test.

### Rewriter

- **Model.** Qwen3-4B-Instruct. Its own weights stay **frozen**. **LoRA** adds small trainable
  matrices (rank 16, alpha 32, dropout 0.05) to every attention and MLP projection, about 0.8% of the
  parameters.
- **Data.** Chat-formatted pairs: the prompt is the production privacy instructions plus the report,
  and the target is the gold summary.
- **Loss.** It covers only the summary tokens (`completion_only_loss`), so the model learns to write
  summaries, not to copy prompts.
- **Settings.**

  | Setting | Value |
  |---|---|
  | Data | 3,000 examples, 1 epoch |
  | Learning rate | 2e-4, cosine schedule |
  | Batch | 4 with gradient accumulation to an effective 16 |
  | Precision | bf16, with gradient checkpointing |
  | Max length | 1,024 tokens |

  The run is limited to 3,000 examples because this GPU trains a 4B model at about 400 tokens/s. The
  full 10k set for 2 epochs would take about 10 hours; 3k for 1 epoch takes about 1.5 hours, which is
  enough to show what fine-tuning does.
- **Evaluation.** Greedy decoding (no sampling), so the results can be repeated. It measures the
  identifier leak rate, ROUGE-L, BERTScore and speed against the hosted models.

### Why it is set up this way

- **Test is touched once.** This answers comment 13: dev picks the epoch, thresholds and model.
- **Every comparison is like for like.** This answers comment 14: the same split, metrics and seeds,
  with speed and cost recorded.
- **Every ablation changes one thing.** This answers comment 15: one flag on the same script.

All the runs are listed in `ml/scripts/run_experiments.sh`.

---

## 4. Integration into the product (all behind flags; defaults unchanged)

The models run in a **local ML server** (`ml/awaazbench/serve.py`, FastAPI, port 8100), so the backend
does not need PyTorch. The backend talks to it through `backend/app/ml_client.py`. **Every call has a
fallback**: if the server is off, slow or broken, the backend keeps its current behaviour.

### Model gateway (`/gateway`)

Staff choose, while the app runs, which model serves each task. There is no `.env` edit and no restart.

- **Page:** `frontend/app/gateway/page.tsx`. It uses the reviewer login.
- **API:** `GET /api/gateway`, `PUT /api/gateway` (changes; `null` resets a value to `.env`), and
  `POST /api/gateway/preset`.
- **Logic:** `backend/app/gateway.py`.
- **What can be chosen:**
  - the hosted model and the hosted drafting model;
  - the local model, and which agents run on it;
  - the trained-model server address;
  - the privacy detector (regex / trained tagger / both);
  - the LLM second read;
  - the drafter (hosted agent / trained rewriter);
  - the classifier and its confidence threshold;
  - the embedding model;
  - the reranker.

  Each option shows the measured result behind it.
- **Presets:**
  - **Original:** everything as before this work.
  - **Trained models** (recommended): tagger, classifier and fine-tuned encoders; agents and drafting
    stay hosted.
  - **Private:** local tagger, local rewriter, and the intake, privacy and misuse agents on the local
    LLM.
- **Provider health:** hosted API key, ML server (with its loaded models) and Ollama (with its models).
- **How a change is applied:**
  - every value is validated; if any is invalid, nothing changes;
  - it is saved in the database and loaded at startup;
  - it is applied at once through `config.set_overrides`, so every `get_settings()` caller follows it;
  - it is written to the append-only audit log, which the page shows as "Recent changes".
- **Safety:**
  - the gateway exposes only model-routing settings, never outbound or staff settings;
  - the location and alert agents can never be routed to the local LLM.
- **Tests:** `backend/tests/test_gateway.py` (8 tests).

| Setting (`.env`) | What it does | Where |
|---|---|---|
| `ML_SERVER_URL=http://127.0.0.1:8100` | turns the ML server on | `config.py` |
| `PII_BACKEND=tagger` | the local tagger extracts identifiers; the case is **not** sent to the hosted model for this step | `tools/privacy.py` |
| `PII_BACKEND=hybrid` | tagger + hosted extraction | `tools/privacy.py` |
| (tagger on) | the final public-text check runs scanner → **local tagger** → LLM review. The tagger fails closed; its findings also go back to the Drafting Agent so it rewrites | `privacy.full_check`, `agents/drafting.py` |
| `DRAFTING_BACKEND=local` | police text from the record template, public text from the local rewriter, then the same final gate | `workflows/report.py` |
| `CLASSIFY_REPORTS=true` | fills harassment type when intake left it "other" and the classifier is at least `CLASSIFY_MIN_CONFIDENCE` (0.90) sure, and adds an urgency estimate | `workflows/report.py` |
| `EMBEDDING_PROVIDER=local` | fine-tuned matching encoder, plus a separate duplicate encoder, each with its dev-tuned threshold | `embeddings.py`, `tools/similarity.py`, `abuse/cases.py` |
| `LOCAL_LLM_AGENTS=intake_agent,...` | runs the listed agents on the local Ollama model; the location and alert agents always stay hosted | `llm.py` |
| `MATCHING_RERANK=true` | cross-encoder reranks the top 10 communities | `tools/similarity.py` |

The integration has its own tests (`backend/tests/test_ml_integration.py`), 13 of them:

- each feature works with the server;
- each feature falls back without it;
- privacy fails closed when the tagger is down;
- regex mode never calls the server;
- emergency agents never run locally;
- duplicate linking uses the duplicate encoder.

The full backend suite passes (212 tests). One existing test,
`test_filing_does_not_wait_for_the_model`, is timing-sensitive: it failed once while the machine was
busy generating data, and passed 3 of 3 times on its own.

---

## 5. Files

```
ml/
  pyproject.toml              own uv project: PyTorch 2.11 + CUDA 12.8 (needed for the 5070 Ti), transformers,
                              sentence-transformers, peft, trl, bitsandbytes, rouge-score, bert-score, fastapi
  awaazbench/
    schema.py                 labels and the record format
    pools.py                  names, cities/areas/landmarks, invented organisations, phone/CNIC/plate generators,
                              and the train/test split of every pool
    scenarios.py              deterministic scenario sampling (synthetic and SafeCity-seeded)
    markup.py                 [[LABEL|text]] parser -> exact offsets
    validate.py               language, duplication, untagged-identifier and summary-leak checks; leaks()
    llm.py                    async OpenRouter client (retries, cost tracking, parameter fallbacks)
    generate.py               the generator: prompts, annotation pass, quality gates, resume
    real.py                   SafeCity + Urdu NER converters
    dupes.py                  same-event / near-miss pair generator
    finalize.py               dedupe, near-duplicate removal, dataset statistics
    metrics.py                strict and privacy span metrics
    baselines.py              regex / regex+known / zero-shot LLM baselines
    tagger.py                 Model 1: training, evaluation, inference wrapper
    rewriter.py               Model 2: LoRA training, evaluation, local generation
    classifier.py             Model 3: multi-task training, TF-IDF baseline, inference wrapper
    communities.py            40-community catalogue + graded relevance
    matching.py               Model 4: matching and duplicate baselines, fine-tuning, evaluation
    serve.py                  the local ML server
  scripts/
    gpu_check.py              confirms CUDA (87.8 bf16 TFLOPS measured)
    download_real_data.py     fetches SafeCity, harassment-analysis and the Urdu NER corpora
    run_experiments.sh        every experiment, in order (the results chapter is reproducible from this)
  tests/                      generator and metric unit tests (16)
  data/                       generated data (data/awaazbench/*.jsonl); raw third-party data is gitignored
backend/app/ml_client.py      backend side of the integration
docs/WORK_DONE.md             this file
```

---

## 6. Things that went wrong, and what was learnt (useful for the viva)

- **Generation hung with no output.** Each record makes two calls in sequence (generate, then
  annotate). With a limit only on *calls*, every record's first call queued ahead of every second
  call, so nothing finished. The fix was to also limit records in flight. This is a classic
  starvation bug.
- **The rate limits of one provider slowed everything.** llama-4-scout returned HTTP 429 often. The
  fix was to give up fast on a 429 and switch the next attempt to a different model.
- **The language label is fuzzy.** "Mixed" versus "Roman Urdu" has no hard line, so the requested
  language was replaced with a label measured from the text, and only a wrong *script* is rejected.
- **Real organisation names.** Combining common words ("Crescent" + "Textiles") recreated real
  companies. All organisation prefixes are now invented words, so no real company is described as a
  harasser's workplace.
- **The Hugging Face download stalled** on the Xet transfer backend; plain HTTP works.
- **OpenRouter credit ran out** at about $10 used (the key's $50 limit is a cap, not a balance).
  Failed calls are not charged, and credit errors were removed from the rejection statistics. After
  $10 more credit, the eval splits were generated first and training data was not topped up.
- **transformers 5 crashed on Windows.** It loads "hub kernels" by default, and they need Triton,
  which has no Windows build. `USE_HUB_KERNELS=0` is now set in `awaazbench/__init__.py`.
- **4-bit QLoRA was not faster.** The rewriter's slowness was not memory spill, so the training set
  was sized to the GPU instead (3k examples, 1 epoch).
- **The judge caught a hallucination that ROUGE rewarded.** The first rewriter named a city the
  report never mentions in 63% of summaries, copied from gold summaries that had the same flaw.
  Dropping the bad targets did not help; repairing them did (section 3a.4). Reference-based metrics
  cannot see an error that the references share.
- **mDeBERTa-v3 would not train.** In bf16 its gradients became NaN. In fp32 it trained but predicted
  nothing (F1 0). The classifier version collapsed the same way. It is reported as a negative result
  and not tuned further, because three other encoders work.
- **A post-processing step is model-specific.** It fixed XLM-R's subword boundaries (+0.06 F1) but
  lowered MuRIL's recall, whose boundaries were already clean.
- **The matching labels could have been memorised.** A holdout of 10 unseen communities showed that
  the fine-tuned matcher generalises, and that the reranker's extra gain did not.
- **One backend test is timing-sensitive.** `test_filing_does_not_wait_for_the_model` polls for 4 s and
  can time out when the machine is busy. It fails then, but passes on its own.

---

## 7. The pipeline: what is done and what remains

The full pipeline, start to finish:

```
 real data download ──► convert ──┐
                                  ├──► AwaazBench ──► finalize ──► baselines ──► train + ablations ──► report ──► serve ──► product flags ──► end-to-end check
 synthetic generation ────────────┤     (dedupe, near-dup removal, stats)
 SafeCity-seeded generation ──────┤
 duplicate-pair generation ───────┘
```

| # | Stage | Command | Status |
|---|---|---|---|
| 1 | ML environment (CUDA PyTorch, GPU check) | `uv sync`, `scripts/gpu_check.py` | ✅ done |
| 2 | Download real datasets | `scripts/download_real_data.py` | ✅ done |
| 3 | Convert SafeCity + Urdu NER | `python -m awaazbench.real` | ✅ done |
| 4 | Synthetic generation (train / dev / test / adversarial) | `python -m awaazbench.generate` | ✅ done (train stopped at 6,973 of 8,000 when credit ran low; enough) |
| 5 | SafeCity-seeded generation | `generate --source safecity` | ✅ done |
| 6 | Duplicate pairs | `python -m awaazbench.dupes` | ✅ done |
| 7 | Finalise: dedupe, near-duplicate removal, stats | `python -m awaazbench.finalize` | ✅ done |
| 8 | Baselines: regex, regex + known names, 2 hosted LLMs | `run_experiments.sh baselines` | ✅ done (see 3.1) |
| 9 | Tagger: 5 models, 3 seeds, source ablations, learning curve, cross-lingual | `run_experiments.sh tagger tagger_ablations tagger_extra followup` | ✅ done (mDeBERTa did not train; MuRIL 3 seeds) |
| 9b | Human label check page (150 test records, stratified by language) | `scripts/make_check_page.py` → open `ml/data/check/check.html`; `scripts/score_check.py answers.json` | ✅ built, **waiting for you to check** |
| 9c | Agents on a local LLM: `LOCAL_LLM_AGENTS` (per agent) or `MODEL_DEFAULT=local:<model>` (all), through Ollama | backend `llm.py` | ✅ measured (quick run): not ready for the emergency agents, which are now forced to stay hosted |
| 9d | LLM judge for the rewriter (hallucination, missing facts, leftover identifiers; same 150 reports for every system; judge = claude-haiku, not one of the systems) | `python -m awaazbench.judge` | ✅ done (found the invented-city problem, fixed in v3) |
| 10 | Classifier: TF-IDF, multi-task, seeds, single-task, data ablations, mDeBERTa | `run_experiments.sh classifier` | ✅ done |
| 11 | Matching: hash, BM25, 3 zero-shot encoders, 2 fine-tuned encoders, 2 rerankers, unseen-community holdout | `run_experiments.sh matching followup2` | ✅ done |
| 12 | Duplicates: hash, 3 zero-shot encoders, fine-tuned e5 | `run_experiments.sh dupes` | ✅ done |
| 13 | Rewriter: 2 hosted models, Qwen3-4B zero-shot, LoRA v1 / v2 / v3 + judge | `run_experiments.sh rewriter followup followup2` | ✅ done (v3 chosen) |
| 14 | Results report: tables, plots, failure cases | `python -m awaazbench.report` → `ml/results/REPORT.md` | ✅ done |
| 15 | Update this document with the final numbers | – | ✅ done (section 3a) |
| 16 | Point the ML server at the best models (`ml/serve.json`) | `uvicorn awaazbench.serve:app --port 8100` | ✅ done; all six models smoke-tested offline (section 3a.5) |
| 17 | Turn the flags on in `.env` and run a real report end to end through the app | – | ⬜ to do |
| 18 | Thesis material: dataset card, methodology figures, results chapter | – | ⬜ to do |
| 19 | Push the branch, open a PR, merge | – | ⬜ to do (on request) |

Steps 9–13 ran as background jobs, about 10 hours of GPU time in total.

**Still optional, if time allows:**

- an 8B QLoRA rewriter;
- the tagger used to mask the input before the rewriter (a pipeline ablation);
- a human-written test set from classmates, added as one more split;
- exporting the rewriter to GGUF for Ollama.

### After this: the other review comments

Several of them now have material ready from this work:

- **2** (what is shared with external LLMs): `PII_BACKEND=tagger` and `DRAFTING_BACKEND=local` keep the
  narrative on the machine.
- **12** (dataset size and Urdu coverage): about 11k records and about 60k spans in three languages.
- **13** (independent test): different generator families, disjoint pools, near-duplicate removal,
  dev-only tuning.
- **14** (model comparison): quality, variance, latency and cost on the same test set.
- **15** (ablations): data sources, learning curve, single- vs multi-task, rerankers.
- **16** (AI vs deterministic in time-critical paths): millisecond local models against
  multi-second LLM calls.
- **17** (robustness): the adversarial split, with prompt injection, obfuscated numbers and names that
  are common words.

## 8. How to reproduce

```bash
cd ml
uv sync                                         # installs CUDA PyTorch etc.
uv run python scripts/gpu_check.py
uv run python scripts/download_real_data.py     # real datasets
uv run python -m awaazbench.real                # convert them
uv run python -m awaazbench.generate --split train --n 8000          # needs OPENROUTER_API_KEY in ../.env
uv run python -m awaazbench.generate --split test --n 1000
uv run python -m awaazbench.generate --source safecity --split train --n 2500
uv run python -m awaazbench.finalize
bash scripts/run_experiments.sh
uv run uvicorn awaazbench.serve:app --port 8100  # local ML server for the backend
```
