# Strengthening the AI contribution: work done so far

Status as of 29 December 2026. This answers review comment 10 (*"most of the AI work involves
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
| 2 | **Local anonymising rewriter** (Qwen3-4B + LoRA) | hosted Drafting Agent for the public text | 10, 2, 14, 15 |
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
| **SafeCity** (Karlekar & Bansal, EMNLP 2018) | 9,892 real crowd-sourced harassment stories from South Asia | Classifier training and a **real-text test set**. Harassment type is mapped from the key-element annotations of Liu et al. (2019), giving 3,674 labelled real stories |
| **SafeCity-seeded** | The same real stories, rewritten by an LLM with injected identifiers (exact tags), some translated into Roman Urdu / Urdu | Tagger training on real narrative structure. Seeds from SafeCity's *test* split go only into our test split. This is the "surrogate" method used in clinical de-identification |
| **Urdu NER corpora** (IJCNLP-08, UNER, MK-PUCIT, Jahangir) | 17,288 real Urdu news sentences with PERSON / ORG / LOCATION | Extra tagger training for Urdu script. Their LOCATION tags include cities, which we do not tag, so those tokens are **ignored by the loss** (partial-label training). **Jahangir is held out** as a real-text Urdu test set |
| **Roman Urdu sentences** (20k) | Real Roman Urdu text | Downloaded; reserved for domain-adaptive pre-training (optional ablation) |

The raw third-party data and anything derived from it are **not committed**. SafeCity asks users not
to redistribute it. `ml/scripts/download_real_data.py` and `python -m awaazbench.real` rebuild it.

### 2.6 Current size (generation was paused when the OpenRouter credit ran out, then resumed)

| Split | Records |
|---|---|
| synthetic train | 6,973 |
| SafeCity-seeded train | 1,962 |
| synthetic dev / test / adversarial | being generated now (targets 600 / 1,000 / 400) |
| seeded dev / test | being generated now (targets 300 / 500) |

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
- **Pilot result** (50 records, only a first sign, not a final result):

  | Method | Identifiers leaked | Strict F1 |
  |---|---|---|
  | regex scanner alone | 82% | 0.28 |
  | regex + known names | 30% | 0.46 |

  Even when it knows the names, today's scanner misses indirect identifiers and dates. That gap is
  what the tagger is meant to close.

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

## 4. Integration into the product (all behind flags; defaults unchanged)

The models run in a **local ML server** (`ml/awaazbench/serve.py`, FastAPI, port 8100), so the backend
does not need PyTorch. The backend talks to it through `backend/app/ml_client.py`. **Every call has a
fallback**: if the server is off, slow or broken, the backend keeps its current behaviour.

| Setting (`.env`) | What it does | Where |
|---|---|---|
| `ML_SERVER_URL=http://127.0.0.1:8100` | turns the ML server on | `config.py` |
| `PII_BACKEND=tagger` | the local tagger extracts identifiers; the case is **not** sent to the hosted model for this step | `tools/privacy.py` |
| `PII_BACKEND=hybrid` | tagger + hosted extraction | `tools/privacy.py` |
| (tagger on) | the final public-text check runs scanner → **local tagger** → LLM review. The tagger fails closed; its findings also go back to the Drafting Agent so it rewrites | `privacy.full_check`, `agents/drafting.py` |
| `DRAFTING_BACKEND=local` | police text from the record template, public text from the local rewriter, then the same final gate | `workflows/report.py` |
| `CLASSIFY_REPORTS=true` | fills harassment type when intake left it "other", and adds an urgency estimate | `workflows/report.py` |
| `EMBEDDING_PROVIDER=local` | fine-tuned encoder for matching and duplicates, with its own dev-tuned thresholds | `embeddings.py`, `tools/similarity.py`, `abuse/cases.py` |
| `MATCHING_RERANK=true` | cross-encoder reranks the top 10 communities | `tools/similarity.py` |

The integration has its own tests (`backend/tests/test_ml_integration.py`), 10 of them:

- each feature works with the server;
- each feature falls back without it;
- privacy fails closed when the tagger is down;
- regex mode never calls the server.

The full backend suite passes (209 tests). One existing test,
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
  Failed calls are not charged, and credit errors were removed from the rejection statistics.

---

## 7. What is next

1. Finish dev / test / adversarial / seeded generation (running now), then the duplicate pairs.
2. `python -m awaazbench.finalize`: dedupe, near-duplicate removal, `stats.json` for the dataset card.
3. Run `scripts/run_experiments.sh`. About 4–6 GPU hours: around 15 tagger runs, 9 classifier runs,
   matching, duplicates and the rewriter.
4. Write the results report: tables and plots for every metric above, including failure cases from the
   adversarial split (comment 17).
5. Start the ML server with the best models, set the flags, and run the product end to end.
6. Then move on to the other review comments. Several now have material ready:
   - 2: what is shared with external LLMs;
   - 12: dataset size and Urdu coverage;
   - 13: independent test set;
   - 14: model comparison;
   - 15: ablations;
   - 16: latency;
   - 17: robustness.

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
