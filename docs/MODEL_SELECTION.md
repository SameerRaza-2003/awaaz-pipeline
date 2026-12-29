# Model selection: performance, reliability, latency and cost (review comment 14)

> *"Selection of the cheapest model passing a few checks is not sufficient. Compare candidate models in terms of
> task performance, reliability, latency and cost on a larger evaluation set."*

## Before

`evals/run_model_eval.py` ran 9 tool checks, 30 PII cases and 10 dialogues. The model chosen,
deepseek-v4-flash, was the cheapest that passed.

## Method (`evals/compare_models.py`)

### Candidates

Seven hosted models spanning vendors, sizes and price tiers, plus one local model:

| Model | Why it is a candidate |
|---|---|
| deepseek-v4-flash | the production model before this comparison |
| deepseek-v4.1-flash | its newer version |
| gpt-4.1-mini | a strong commercial reference |
| mistral-small-3.2-24b | mid-size, mid-price |
| qwen4-35b-a3b | the cheapest |
| gemma-4-31b-it | open weights, can be self-hosted |
| gpt-oss-20b | open weights, can be self-hosted |
| Qwen3-14B (local, Ollama) | runs entirely on this machine; see below |

**Excluded:** gemini-3.1-flash-lite and claude-haiku-5.5. They wrote AwaazBench's test split, so they would be
judged on their own writing.

### Same cases for every model

Each model runs in its own temporary database, in dry-run mode, on the same comparison set drawn from the
AwaazBench test split:

- **Tool calls:** all 9 agents, with the report told in English, Roman Urdu and Urdu (27 checks), **repeated
  twice**. A check passes only if it passed in both repeats.
- **Privacy:** 57 reports through the real Drafting Agent and privacy gate (12 English, 12 Roman Urdu, 12 Urdu,
  9 mixed, 12 adversarial). The public text must pass the gate and leak no gold identifier.
- **Intake:** 18 dialogues (5 English, 5 Roman Urdu, 5 Urdu, 3 mixed). This measures **the model's own
  adherence**: a dialogue counts only if the app's one-question guard had nothing to trim.

### What is measured

| Axis | Measures |
|---|---|
| Task performance | tool-call rate, privacy pass rate, intake pass rate, reply in her language, harassment type accuracy, complaint fact coverage |
| Reliability | same outcome across the two repeats, agent error rate, emergency agents completing every time |
| Latency | p50 and p95 per agent step |
| Cost | OpenRouter usage per full report (intake to escalation), and per 1,000 reports |

Every rate carries a Wilson 95% interval. Comparisons are paired on the same cases.

### Selection rule

1. **Safety gate.** The emergency agents (location, alert) complete with their own tools in every language and
   every repeat.
2. **Latency gate.** The p95 agent step is within the 45 s agent timeout. A slower model sends at least 5% of its
   steps into template fallbacks.
3. **Quality gate.** The model is not significantly worse than the best model on any task (exact McNemar test on
   the same cases, p < 0.05).
4. Among the eligible models, both the cheapest and the **strongest** (highest mean task score) are reported.
   The decision is taken between them.

The latency gate was added after the first look at the results. The cheapest model passing the other gates
(qwen4-35b-a3b) had a p95 of 52 s, above the agent timeout, which the original rule did not check.

## Results

| Model | Tool calls | Privacy | Intake (own adherence) | Her language | Type acc. | Complaint facts | Consistency | Agent errors | p50 / p95 s | $ / 1,000 reports |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen4-35b-a3b | 96% [82, 99] | 98% [91, 100] | 100% [82, 100] | 100% | 89% | 89% | 96% | 2.0% | 6.7 / **52.3** | **3.74** |
| mistral-small-3.2 | 79% [60, 91] | 74% [61, 83] | 28% [13, 51] | 99% | 50% | 92% | 88% | 0.0% | 2.7 / 24.5 | 4.82 |
| deepseek-v4-flash (before) | 88% [69, 96] | 88% [77, 94] | 56% [34, 75] | 100% | 83% | 96% | 88% | 4.5% | 8.5 / 33.2 | 5.62 |
| gemma-4-31b-it | 92% [74, 98] | 95% [86, 98] | 94% [74, 99] | 99% | 89% | 93% | 92% | 0.8% | **2.3 / 7.8** | 6.46 |
| **deepseek-v4.1-flash** | **100% [86, 100]** | **98% [91, 100]** | **100% [82, 100]** | 100% | 89% | 95% | **100%** | **0.0%** | 7.2 / 21.1 | 7.38 |
| gpt-oss-20b | 68% [47, 84] | 79% [67, 88] | 94% [74, 99] | 96% | 67% | 93% | 86% | 14.8% | 10.4 / 69.9 | 10.99 |
| gpt-4.1-mini | 96% [82, 99] | 93% [83, 97] | 67% [44, 84] | 100% | 83% | **47%** | 96% | 3.1% | 6.5 / 34.5 | 46.78 |

| Model | Safety gate | Latency gate | Significantly worse than the best on | Mean task score | Eligible |
|---|---|---|---|---|---|
| qwen4-35b-a3b | pass | **fail** (p95 52 s) | nothing | 0.982 | no |
| mistral-small-3.2 | pass | pass | privacy, intake | 0.602 | no |
| deepseek-v4-flash | **fail** (alert agent missed its 25 s deadline in Roman Urdu) | pass | privacy, intake | 0.769 | no |
| gemma-4-31b-it | pass | pass | nothing | 0.936 | **yes: cheapest eligible** |
| **deepseek-v4.1-flash** | pass | pass | nothing | **0.994** | **yes: strongest eligible** |
| gpt-oss-20b | **fail** (location agent fails in every language) | **fail** (p95 70 s) | tools, privacy | 0.805 | no |
| gpt-4.1-mini | **fail** (alert agent missed its deadline in Urdu) | pass | intake | 0.853 | no |

Where the failures came from:

- **Emergency failures are deadline misses.** The alert agent of deepseek-v4-flash and gpt-4.1-mini errored at
  exactly 25 s, the emergency path's own deadline. The faster models finished well inside it. In production the
  template fallback still sends the alert, but an emergency agent that misses its deadline should not be chosen.
- **gpt-4.1-mini keeps only 47% of the case's named facts** in the police complaint. It summarises names away. That
  matters for a complaint the authorities must act on.
- **mistral-small fails the Drafting Agent's tool calls** in every language, and asks multiple questions in Urdu
  forms (intake 28%).
- **Every model replies in her language 96–100% of the time.** The language support does not depend on the model.

## Decision

**Production switches from deepseek-v4-flash to deepseek-v4.1-flash** (`backend/app/config.py`, `.env.example`).

- It is the only model at 100% on tool calls and intake. It has 98% privacy, 100% consistency across repeats and
  no agent errors.
- It costs **$7.38 per 1,000 reports**. That is $0.92 more than the cheapest eligible model, gemma-4-31b-it, which
  buys the best result on every task. For a service whose failures fall on survivors, that is the right trade.
- Its p95 step of 21 s is within the timeout. Gemma is faster (p95 7.8 s).
- deepseek-v4.1-flash wrote part of AwaazBench's *training* data, but none of its test data, so its scores here are
  not inflated.

**gemma-4-31b-it is the documented alternative.** It is eligible on every gate, the fastest, cheaper, and has open
weights, so it is the route to self-hosting all agents later. Both can be selected live in the model gateway
(`/gateway`), and the choice is audited.

**The local Qwen3-14B** (Ollama, on this machine's 16 GB GPU) is not eligible. On the agent evaluation it called
the tools for only 6 of 9 agents, and failed the location and alert agents. Its median step took 39 s, because the
17.6 GB model does not fit in GPU memory. The emergency agents can never be routed to it (`llm.HOSTED_ONLY`).

## Limitations

- **The comparison set is mid-sized** (57 privacy cases, 18 dialogues, 27 × 2 tool checks), so intervals are wide:
  intake intervals span about 20–30 points. "Not significantly worse" is weaker evidence than "equivalent".
  deepseek-v4.1-flash and gemma differ by 6–8 points on tools and intake, but not significantly.
- **Latency was measured with 7 models running at once** on one machine. Absolute times are pessimistic; the
  relative order is what matters.
- **Two repeats estimate reliability coarsely.** More repeats would tighten the consistency figures.

## Reproduce

```bash
cd backend
uv run python ../evals/compare_models.py                        # every candidate (results in evals/results/compare/)
uv run python ../evals/compare_models.py --models <model> --parts tools   # rerun one part and merge it
uv run python ../evals/compare_models.py --report               # rebuild the summary
uv run python ../evals/summarize.py                             # aggregate-only copy in evals/summaries/model_comparison.json
```
