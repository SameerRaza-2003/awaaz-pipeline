# Urdu / Roman Urdu support and a larger evaluation (review comment 12)

> *"The evaluation dataset is too small (9 tool-call checks, 30 PII cases, 10 dialogues and 6 matching cases).
> Increase the number and diversity of test cases, particularly for Urdu and Roman Urdu. Harassment Reporting
> should support Roman Urdu/Urdu."*

## Status before this work

| Part of the comment | Before |
|---|---|
| Model-level evaluation | Already addressed by AwaazBench: 1,275 test + 277 adversarial reports in 4 language forms, plus real data (`docs/WORK_DONE.md`) |
| Agent evaluation named by the reviewer (`evals/`) | **Unchanged**: 9 tool checks, 30 PII cases generated from one sentence template per language, 10 dialogues, 6 matching cases |
| Reporting in Urdu / Roman Urdu | **Not supported.** Since 17 October 2026 Awaaz replied only in English, the fallback interview was English-only, and Urdu text had no Urdu font |

## 1. Reporting in Urdu and Roman Urdu (product)

The design rule is that **Awaaz follows the survivor's language, message by message**. There is no language
setting for her to find.

- **Detection** (`backend/app/language.py`). Each message is classed as English, Roman Urdu or Urdu script:
  - script counts identify Urdu script;
  - a list of Roman Urdu function words separates Roman Urdu from English (common English words such as "he"
    are excluded);
  - a message too short to tell, such as a city name, "skip" or a number, keeps the conversation's language.
- **The Intake Agent** is told on every turn which language she is using, and replies in it. Its prompt changed
  from "always reply in English" to "reply in the language she writes in, in the same script".
- **Every fixed message exists in all three languages:** the greeting (which tells her she may write in Roman Urdu
  or Urdu), all nine fallback-interview questions used when the LLM is unavailable, and the "preparing your
  drafts" and "please say that again" replies. Urdu and Roman Urdu skip words are recognised ("pata nahi",
  "پتہ نہیں", "چھوڑیں").
- **One question per reply, in every language.** The evaluation found the model asking two questions at once in
  Urdu and Roman Urdu ("...? Aur ...?"). A prompt instruction did not change this measurably. A deterministic
  guard (`language.one_question`) now keeps the reply up to its first question, plus any later statements such as
  "this goes only to the authorities", and drops the extra question for a later turn. It counts how often it
  trims, so the model's own adherence stays measured.
- **Frontend.** Messages containing Urdu script render in Noto Nastaliq Urdu, which is loaded only when Urdu is on
  screen, with the tall line height Nastaliq needs. Chat bubbles already used `dir="auto"` for right-to-left text.
- **Unchanged on purpose:**
  - The drafts for the authorities and the public stay in English.
  - Danger is still detected only by the Intake Agent, never by keyword lists. This keeps the project's earlier
    decision (17 October, "drop keyword lists").
- **Tests** (`backend/tests/test_language.py`, 6 tests):
  - language detection;
  - all three languages present for every fixed message;
  - the fallback interview following Urdu and Roman Urdu, and switching when she switches;
  - Urdu skip words;
  - the agent receiving her language;
  - the one-question guard.

## 2. The larger, more diverse agent evaluation

The new cases come from **AwaazBench's test and adversarial splits** (`evals/bench_cases.py`):

- written by model families never used for training data (Gemini, Claude);
- names and places disjoint from training;
- near-duplicates of training removed;
- exact gold identifier spans.

Sampling is stratified by language and harassment type with a fixed seed. Only committed synthetic files are
used, so anyone can rerun the evaluation.

| Check | Before | Now |
|---|---|---|
| Tool calls | 9 (English) | **27**: every agent with the report told in English, Roman Urdu and Urdu |
| Privacy (end-to-end drafting + gate) | 30 template cases | **210**: the 30 + 180 AwaazBench reports (49 English, 54 Roman Urdu, 45 Urdu, 32 mixed; 30 adversarial), all 7 harassment types |
| Intake dialogues | 10 | **64**: the 10 + 54 (19 English, 19 Roman Urdu, 17 Urdu, 9 mixed) |
| Matching | 6 | **756** test queries through the backend's own matcher, 40 communities |

**New measures:**

- is the reply in her language;
- is the harassment type right, against the gold label;
- how many named facts the police complaint keeps;
- how many drafts are published with a leak, as opposed to held back for her to edit;
- per-language breakdowns of everything.

**Harness quality fixes found while doing this:**

- Each agent is now scored only on its own tool calls. Before, one agent's emails could count for another.
- Steps skipped by design, for example community emails when the public text is held, are marked not
  applicable instead of failed.
- Failed agent runs are recorded with their error.
- Style failures are recorded with the offending reply.
- Cases can run concurrently (`--concurrency`), which made 274 cases practical. Running them exposed a real
  storage issue: "database is locked" with 6 concurrent interviews. The fixes were a 30-second SQLite busy timeout
  and no database session held across a network call.

## 3. Results (deepseek-v4-flash, the production model)

Aggregates are in `evals/summaries/`. Full per-case output is in `evals/results/` (local).

### Tool calls: 26 of 27 (96%)

English, Roman Urdu and Urdu each pass every agent, except one run where the community-email agent hit its
40-step limit on the Urdu report. Its template fallback still sends the emails. An earlier run on a heavily loaded
machine also lost three English checks to timeouts that did not recur, which is why the model comparison
repeats every check.

### Privacy, end to end (210 reports)

| Configuration | Passed | Published with a leak | Held back for her to edit | English / Roman Urdu / Urdu / mixed passed |
|---|---|---|---|---|
| Original (regex scanner + LLM review) | 82.9% | **12.9%** | 4.3% | 73% / 88% / 93% / 75% |
| **Trained tagger on** (`PII_BACKEND=tagger`) | **85.7%** | **4.8%** | 5.2% | 81% / 92% / 85% / 81% |

- Paired on the same reports, 19 leaks reach publication only under the original setup and 2 only with the
  tagger (exact McNemar p ≈ 0.0002).
- The leaks the original gate lets through are mostly named places (Allama Iqbal Chowk, E-11, Aabpara Market) and
  quasi-identifiers ("the only woman living alone in the building"). These are exactly what the trained tagger is
  for.

### Complaint drafting

The police complaint keeps **92.3%** of the case's named facts (people, organisation, contact, address).
Matching handles Urdu-script and Latin spellings of the same name.

### Intake (64 dialogues)

| Version | Passed | English / Roman Urdu / Urdu / mixed | Notes |
|---|---|---|---|
| Before the one-question guard | 55% | 95% / 21% / 76% / 0% | every failure was a reply with two or more questions |
| Prompt instruction added | 52% | 89% / 26% / 53% / 22% | no measurable change |
| **With the guard** | **100%** | **100% / 100% / 100% / 100%** | the guard trimmed 13.3% of replies |

In every version:

- the reply was in her language 99.7–100% of the time;
- the harassment type was correct 89–93% of the time;
- every dialogue reached the drafts, with at least 80% of the required facts.

### Matching (756 test queries from reports in four language forms)

| Embedding provider | nDCG@5 | P@1 | Selection F1 |
|---|---|---|---|
| Hashing (offline fallback) | 0.337 | 0.263 | 0.162 |
| bge-m3 (hosted, production before) | 0.439 | 0.441 | 0.362 |
| **Fine-tuned e5 (local)** | **0.833** | **0.982** | **0.781** |

The fine-tuned encoder is steady across reports written in English (0.835), Roman Urdu (0.829), Urdu (0.839)
and mixed (0.839).

## 4. Limitations

- **The dialogues are scripted.** The survivor's follow-up answers are fixed per language and do not react to the
  question asked, the same design as the original 10. A simulated survivor would be more realistic but adds an
  LLM in the loop.
- **The test reports are machine-written**, though by families never used for training. The human label check
  (`ml/data/check/check.html`) and human-written reports would strengthen this.
- **The drafts she reviews are in English.** A survivor who reads only Urdu sees English drafts. Showing a
  summary of the drafts in her language is the next step.
- **Reply-language detection** uses the same detector as the product. It is unit-tested, but it is not an
  independent judge.

## Reproduce

```bash
cd backend
uv run python ../evals/run_model_eval.py --models deepseek/deepseek-v4-flash --concurrency 6
PII_BACKEND=tagger ML_SERVER_URL=http://127.0.0.1:8100 uv run python ../evals/run_model_eval.py --models deepseek/deepseek-v4-flash --concurrency 6 --parts pii --tag trained-tagger
for p in hash openrouter local; do EMBEDDING_PROVIDER=$p ML_SERVER_URL=http://127.0.0.1:8100 uv run python ../evals/matching_eval.py --bench; done
uv run python ../evals/summarize.py
uv run pytest tests/test_language.py
```
