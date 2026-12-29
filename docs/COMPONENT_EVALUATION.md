# Quantitative evaluation of the AI components (review comment 15)

> *"Provide quantitative evaluation of the AI components, particularly multilingual PII detection, complaint
> drafting and community matching. Include relevant metrics and ablation studies to establish the significance
> of the individual components."*

This document gives, for each AI component:

- the metric;
- a 95% confidence interval;
- a paired significance test against the alternative;
- ablations that remove or change one component at a time.

Everything is recomputed from per-item predictions by `python -m awaazbench.significance`
(`ml/awaazbench/significance.py`). The tables are reproduced in `ml/results/REPORT.md` section 6. The test splits
were never used for any choice: dev chose epochs, thresholds and models.

## Method

- **Confidence intervals.** These use a bootstrap with 2,000 resamples that resamples whole reports.
  Identifiers in one report are not independent, so resampling individual identifiers would give intervals that
  are too narrow.
- **Paired tests.** Two systems are always compared on the same items: the same identifiers, reports, queries or
  drafts.
  - For yes/no outcomes (identifier protected, summary leaks, answer correct) we use an **exact McNemar test**.
    Only the items where the two systems disagree carry information.
  - For scores (F1, nDCG, the judge's 1–5 rating) we use a **paired bootstrap** of the difference.
- **Inputs are saved per item.** Baseline predictions are stored as character offsets only (no text), along with
  per-item judge scores and per-draft gate flags. Anyone can rerun the tests.
- **Reproducibility check.** The hosted-LLM baselines were re-run with prediction saving. They reproduced the
  earlier aggregates closely: deepseek privacy recall 0.889 against 0.885 before, gpt-4.1-mini 0.880 against
  0.881.

## 1. Multilingual PII detection

Test split: 1,275 reports with 5,738 gold identifiers.

| System | Privacy recall [95% CI] | Strict F1 [95% CI] |
|---|---|---|
| Regex scanner (production before) | 0.149 [0.138, 0.161] | 0.241 |
| Regex + survivor's own names | 0.673 [0.661, 0.686] | 0.372 |
| deepseek-v4-flash, zero-shot | 0.889 [0.880, 0.897] | 0.861 |
| gpt-4.1-mini, zero-shot | 0.880 [0.871, 0.889] | 0.815 |
| Trained tagger, raw | 0.920 [0.912, 0.927] | 0.812 |
| **Trained tagger + post-processing** | **0.921 [0.913, 0.930]** | **0.871** |

Recall by language for the trained tagger, against deepseek:

| Language | Trained tagger | deepseek |
|---|---|---|
| English | [0.911, 0.937] | [0.912, 0.936] (overlap) |
| Roman Urdu | **[0.901, 0.927]** | [0.852, 0.883] |
| Urdu script | **[0.915, 0.950]** | [0.849, 0.889] |

The gain over the hosted LLM is in the two Urdu forms.

| Comparison | Recall difference [95% CI] | McNemar p (identifiers) | Strict F1 difference |
|---|---|---|---|
| Tagger vs deepseek | **+0.033 [+0.025, +0.040]** | 4e-18 | +0.010 (p = 0.022) |
| Tagger vs gpt-4.1-mini | **+0.041 [+0.033, +0.050]** | 1e-23 | +0.056 (p < 0.001) |
| Tagger vs regex | +0.772 | < 1e-300 | +0.630 |
| **Ablation: post-processing on vs off** | +0.001 [−0.003, +0.006] (n.s.) | 0.59 | **+0.059 [+0.052, +0.068], p < 0.001** |
| **Ablation: give the scanner the survivor's names** | +0.524 | < 1e-300 | +0.131 |

Adversarial split (277 reports: prompt injection, obfuscated numbers, Urdu digits, names that are ordinary
words, mixed script):

| Comparison | Recall difference | p | Strict F1 difference |
|---|---|---|---|
| Tagger vs deepseek | **+0.026 [+0.008, +0.044]** | 0.006 | +0.001 (n.s., p = 0.87) |
| Tagger vs gpt-4.1-mini | +0.013 [−0.006, +0.031] (**n.s.**) | 0.19 | +0.027 (p = 0.008) |
| Post-processing on vs off | +0.001 (n.s.) | 1.0 | **+0.069, p < 0.001** |

**Reading.**

- The trained local tagger protects significantly more identifiers than both hosted LLMs on the test split.
- On adversarial inputs it beats deepseek but **ties gpt-4.1-mini**.
- Post-processing does not change recall. Its job is precision: it raises strict F1 by about 6 points,
  significantly. Each claim is made only where the test supports it.

Other ablations (single runs, same test split; full tables in `ml/results/REPORT.md` section 1):

| Change | Privacy recall | What it shows |
|---|---|---|
| Trained on English only | Roman Urdu 0.788, Urdu 0.613 (all languages: 0.916 / 0.916) | The trilingual data is what makes Urdu work |
| Without the real Urdu NER corpora | real Urdu news recall 0.584 (main model 0.664) | Real Urdu text matters for real-world Urdu |
| Without synthetic data | test recall 0.903 (main 0.920) | Synthetic data drives in-domain coverage |
| 500 instead of 8,935 training reports | test recall 0.912, F1 0.761 | Coverage comes early; more data sharpens boundaries |
| XLM-R large instead of base | recall 0.920, 3× slower | Size does not pay |
| 3 seeds of the main model | F1 0.809 ± 0.003, recall 0.921 ± 0.001 | The result is not seed luck |

## 2. Privacy gate: significance of each component

The public-text gate was replayed on the 2,550 real test drafts written by the two hosted rewriters. Gold labels
say whether each draft leaks.

| Gate (drafts written by deepseek) | Leaking drafts caught [95% CI] | Clean drafts flagged |
|---|---|---|
| Regex scanner only (production before) | 0.007 [0.002, 0.013] | 0.000 |
| Scanner + tagger-extracted identifiers | 0.757 [0.722, 0.791] | 0.319 |
| Tagger on the draft only | 0.828 [0.796, 0.858] | 0.512 |
| **Full gate** | **0.884 [0.858, 0.910]** | 0.622 |

| Component added (paired on the 597 leaking drafts) | Extra leaks caught | Lost | McNemar p |
|---|---|---|---|
| Tagger identifiers added to the scanner | 448 | 0 | 3e-135 |
| Tagger on the draft added to that | 76 | 0 | 3e-23 |
| Scanner added to the tagger | 34 | 0 | 1e-10 |

The same holds for drafts written by gpt-4.1-mini: full gate 0.942 [0.923, 0.960], each step significant with
p ≤ 8e-6. **Every component of the gate catches leaks the others miss.**

The cost is false flags on drafts the gold labels call clean. Many of those flags name a real area or landmark
that the gold check misses. A flag sends the draft back for a rewrite; it never publishes anything.

### 2b. The trained tagger inside the real drafting pipeline

The same 210 reports were run end to end through the real Drafting Agent and gate (deepseek-v4-flash), once with
the original setup and once with the trained tagger switched on (`PII_BACKEND=tagger`; `docs/URDU_SUPPORT_AND_EVALUATION.md`).

| Setup | Published with a leak | Held back for her to edit | Passed |
|---|---|---|---|
| Original (regex scanner + LLM review) | 12.9% | 4.3% | 82.9% |
| **Trained tagger on** | **4.8%** | 5.2% | **85.7%** |

Paired on the same reports, 19 leaks reach publication only with the original setup and 2 only with the tagger
(exact McNemar p ≈ 0.0002). The tagger is significant inside the deployed system, not only on the benchmark.

## 3. Complaint drafting

### 3a. Public summary (the text communities and the press see)

1,275 test reports.

| System | Identifiers leaked [95% CI] | Summaries with a leak | Invented city |
|---|---|---|---|
| deepseek-v4-flash (hosted, production) | 0.155 [0.144, 0.167] | 0.468 | 0.202 |
| gpt-4.1-mini (hosted) | 0.150 [0.140, 0.162] | 0.449 | 0.382 |
| Qwen3-4B, not fine-tuned | 0.259 [0.244, 0.273] | 0.624 | 0.441 |
| LoRA v1 | 0.016 [0.013, 0.020] | 0.064 | 0.632 |
| LoRA v2 (flawed targets dropped) | 0.017 [0.013, 0.021] | 0.069 | 0.608 |
| **LoRA v3 (flawed targets repaired)** | **0.017 [0.013, 0.021]** | **0.066** | **0.215** |

| Comparison (paired on the same 1,275 reports) | Rates | McNemar p |
|---|---|---|
| v3 vs deepseek: summaries with a leak | 0.066 vs 0.468 | 5e-136 |
| **Ablation: LoRA fine-tuning on vs off** (same base model) | 0.066 vs 0.624 | 1e-202 |
| **Ablation: repaired vs original targets** (invented city) | 0.215 vs 0.632 | 3e-128 |
| **Ablation: repairing vs dropping flawed targets** (invented city) | 0.215 vs 0.608 | 2e-114 |
| v3 vs deepseek: invented city | 0.215 vs 0.202 | 0.43 (**no difference**) |

Faithfulness, scored 1–5 by an external judge (claude-haiku-5.5, which is not one of the systems) on the same
sampled reports:

| Comparison | Means | Difference [95% CI] | p |
|---|---|---|---|
| v3 vs deepseek | 2.98 vs 3.36 | **−0.38 [−0.51, −0.26]** | < 0.001 |
| v3 vs Qwen3-4B not fine-tuned | 3.06 vs 2.93 | +0.13 [+0.01, +0.25] | 0.046 |

**Reading.**

- Fine-tuning cuts leaking summaries from 47% (the production model) to under 7%.
- Repairing the training targets removed the invented cities down to the hosted level.
- **The hosted model is significantly more faithful.** This is why hosted drafting stays the default and the local
  rewriter is the privacy option.

### 3b. Police complaint (the text the authorities receive)

This is measured end to end through the real Drafting Agent, on 180 AwaazBench reports in four language forms
(`evals/run_model_eval.py`). The measure is the share of the case's named facts the complaint keeps: people,
organisation, contact and address. Matching uses the scanner's own entity matching, which handles Urdu-script and
Latin spellings of the same name.

Result: **92.3% of named facts kept** (deepseek-v4-flash). Per-model figures are in `docs/MODEL_SELECTION.md`.
The template fallback keeps 100% by construction, because it lists every field, but it is not a written
complaint.

## 4. Community matching

941 test queries, 40 communities.

| Method | nDCG@5 [95% CI] | P@1 [95% CI] |
|---|---|---|
| bge-m3 (production before) | 0.422 [0.405, 0.437] | 0.421 [0.389, 0.453] |
| **e5 fine-tuned** | **0.811 [0.801, 0.820]** | **0.963 [0.950, 0.975]** |
| e5 fine-tuned + reranker | 0.850 [0.839, 0.860] | 0.951 [0.936, 0.964] |

| Comparison | nDCG@5 difference [95% CI] | p | McNemar p (P@1) |
|---|---|---|---|
| Fine-tuning vs the production encoder | **+0.389 [+0.373, +0.405]** | < 0.001 | 2e-148 |
| **Ablation: reranker on vs off** | +0.039 [+0.032, +0.046] | < 0.001 | 0.13 (P@1 n.s.) |

Two further results:

- **Unseen communities** (`--holdout`: 10 communities removed from training and scored alone): nDCG@5 0.954
  against 0.757 for bge-m3. The reranker adds nothing there (0.947), so it is optional, not default.
- **Through the backend's own matcher** (`evals/matching_eval.py --bench`, 756 queries from reports in four
  language forms): nDCG@5 0.833 against 0.439 for bge-m3 and 0.337 for hashing. It is steady across source
  languages (0.829–0.839).

## 5. Report classifier

| Test set | XLM-R accuracy [95% CI] | TF-IDF accuracy [95% CI] | Macro-F1 (XLM-R vs TF-IDF) | Difference CI | McNemar p |
|---|---|---|---|---|---|
| Real SafeCity stories (632) | 0.923 [0.900, 0.943] | 0.877 [0.850, 0.902] | 0.796 vs 0.683 | [+0.039, +0.180] | 4e-5 |
| Synthetic test (837) | 0.979 [0.968, 0.987] | 0.949 [0.933, 0.963] | 0.978 vs 0.946 | [+0.014, +0.049] | 2e-4 |

Ablations (single runs; `ml/results/REPORT.md` section 2):

- without the real SafeCity training stories, macro-F1 on real stories falls to 0.661;
- type-only training: 0.825;
- multi-task: 0.796. **Multi-task is not more accurate**; it is kept because one pass gives both answers.

## 6. What this does not show

- All AwaazBench test reports are machine-written, though by model families never used for training data, with
  disjoint names and places. The human label check (`ml/data/check/check.html`) will measure the label error
  rate. A human-written test set would strengthen every result here.
- Single-run ablations (data sources, learning curve, cross-lingual) have no repeated seeds. The 3-seed spread of
  the main model (±0.003 F1) gives a sense of the noise floor.
- Multiple comparisons are not corrected for. Most p-values are far below any correction threshold. The ones near
  0.05 (tagger vs deepseek strict F1 p = 0.022, rewriter vs zero-shot faithfulness p = 0.046) should be read as
  suggestive.

## Reproduce

```bash
cd ml
uv run python -m awaazbench.baselines --split test --methods regex regex_known llm:deepseek/deepseek-v4-flash llm:openai/gpt-4.1-mini
uv run python scripts/eval_narrative_extraction.py
uv run python -m awaazbench.judge --runs hosted-deepseek-v4-flash hosted-gpt-4.1-mini qwen3-4b-zeroshot qwen3-4b-lora qwen3-4b-lora-v2 qwen3-4b-lora-v3
uv run python -m awaazbench.significance
uv run python -m awaazbench.report
```
