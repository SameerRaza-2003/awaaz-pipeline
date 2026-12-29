# The AI work, explained simply

A plain-language version of what we are doing, why, what we found, and whether it is a real
improvement. For the full technical detail, see [WORK_DONE.md](WORK_DONE.md).

---

## 1. The problem we were asked to fix

Your supervisor's comment 10 said, in short:

> "Your AI is just calling ChatGPT-style models and tools. For a BS AI project, show real AI work:
> train something and measure it properly."

That was a fair criticism. Before this work, Awaaz **trained nothing**:

- Hosted AI models (deepseek, through OpenRouter) did all the thinking.
- Regex rules caught phone numbers and emails.
- The tests were tiny: 30 privacy cases and 6 matching cases, some of them used for both tuning and
  testing.

## 2. Our approach in one sentence

**We built our own dataset, trained our own models on your GPU, and measured them fairly against
what Awaaz uses today.**

That is the normal way AI research works: *data → train → compare against a baseline*.

## 3. What we did, step by step

### Step 1: Make a dataset (AwaazBench)

To train a model you need lots of examples with the right answers marked. No such dataset existed for
harassment reports in **Roman Urdu and Urdu**, so we made one.

- **About 11,000 harassment reports** in English, Roman Urdu, Urdu script and mixed language.
- In every report, each identifying detail is **marked exactly**: names, phone numbers, CNIC,
  addresses, workplaces, social handles, number plates, and indirect clues such as "the only female
  engineer on the 3rd floor".
- Each report also has its **harassment type** (workplace, online, transport, …), its **urgency**, and
  a **safe public summary** with nothing identifying in it.

Where the reports came from:

- **Written by AI models,** following strict instructions. Every report then went through automatic
  quality checks, and about 1 in 3 attempts was rejected.
- **Real harassment stories** from the SafeCity dataset (about 10,000 real stories from South Asia),
  with fake identifiers inserted so they can be used to train privacy models.
- **Real Urdu news text** with names marked, to teach the model Urdu script.

The data is split into three parts, the way exams work:

| Part | Size | Used for |
|---|---|---|
| **Train** | 8,935 | What the model learns from: the textbook |
| **Dev** | 757 | Checking progress while training: practice tests |
| **Test** | 1,275 | Scored **once** at the end, never used for any choice: the final exam |
| **Adversarial** | 277 | A trick exam: hidden instructions to the AI, phone numbers written in words, names that are also ordinary words |

To keep the final exam fair:

- the test reports were written by **different AI models** from the training ones;
- they use **different names and places**;
- anything too similar to a training report was **removed**.

### Step 2: Train our own models (on your RTX 5070 Ti)

| Model | What it does | Why Awaaz needs it |
|---|---|---|
| **1. Privacy tagger** | Reads a report and highlights every identifying detail | So the public post never reveals who the survivor is, **without sending her story to an outside company** |
| **2. Local rewriter** | Turns a report into a safe English public summary | Same privacy goal: writing the summary on your own machine |
| **3. Report classifier** | Predicts the harassment type and urgency in milliseconds | Today the type becomes "other" whenever the hosted AI is down |
| **4. Matcher** | Picks which support groups should get a case, and spots duplicate reports | Today this uses a fixed threshold tuned on only 6 examples |

"Training" means taking a model that already understands language (such as XLM-RoBERTa, which knows
100 languages including Urdu) and teaching it our specific task from our examples.

### Step 3: Compare fairly (baselines)

A result means nothing on its own; it only means something compared to the alternative. So each model
is compared against:

- **what Awaaz does today** (regex rules, or the hosted deepseek model);
- **another hosted AI** (gpt-4.1-mini from OpenAI);
- for the summaries, the **same small model before training**.

All of them are scored on the same final exam, with the same scoring rules.

---

## 4. Results (all experiments finished)

### Privacy tagger: the main result

How many identifying details slipped through (the **leak rate**; lower is better):

| Method | Leaked | Runs where? | Cost |
|---|---|---|---|
| Today's regex scanner | **85.1%** | your PC | free |
| Regex + the names the survivor typed in | **32.7%** | your PC | free |
| deepseek-v4-flash (the AI Awaaz uses now) | **11.5%** | outside company | paid; her story leaves your PC |
| gpt-4.1-mini (OpenAI) | **11.8%** | outside company | paid; her story leaves your PC |
| **Our trained tagger** | **7.8%** | **your PC** | **free** |

- **Exact-match score (F1):** ours **0.87**, deepseek 0.86.
- **On the trick exam:** ours found 91% of identifying details, deepseek 89%.
- **Speed:** about **10 ms per report on a normal CPU**. A hosted AI takes seconds.
- **We ran it 3 times with different random seeds** and got the same result each time (±0.003). It is
  not luck.

What else we tried:

- **Bigger model** (XLM-R large): the same score, 3× slower. Not worth it.
- **MuRIL** (a model trained on Indian languages): a little better on paper and best on real Urdu news.
  But it gives different results from run to run, and it flags more safe summaries. We kept it as an
  option for Urdu-heavy use, not as the default.
- **mDeBERTa:** would not train at all. We report that as a failed experiment.
- **Training on English only:** the tagger then misses **39%** of details in Urdu script. This proves
  that our Urdu data is what makes it work in Urdu.
- **Fewer training reports:** with only 500 it still catches 91%. More data mostly makes the edges of
  the highlights more exact.

Things we report honestly:

- **It flags about 27% of the dataset's own "safe" summaries.** Many of those flags are real: phrases
  like "the only woman in her department" *are* identifying, and our generator missed them. The human
  check will tell us how many flags are right.
- **On real Urdu news it never saw, it finds 66% of names.** Real text is harder than generated text.

### Classifier: harassment type and urgency

On **real** SafeCity stories (written by real people, not AI):

| Method | Score (macro-F1; higher is better) |
|---|---|
| Simple word-pattern model (TF-IDF) | 0.68 |
| **Our trained classifier** | **0.80** |
| Ours, trained without the real stories | 0.66 |

- **It misses almost no case in immediate danger** (99–100% caught). It takes about 0.1 s on a CPU.
- **Honest finding:** predicting type and urgency with one model is *not* more accurate than two
  separate models. We kept one model because it is twice as fast.

### Matcher: which support groups get the case

| Method | Ranking score (nDCG@5; higher is better) |
|---|---|
| What Awaaz uses now (bge-m3, fixed threshold) | 0.42 |
| **Our fine-tuned matcher** | **0.81** |
| Our matcher + a second "checker" model | **0.85** |

- **Could it be cheating by memorising our 40 support groups?** We tested that. We trained it
  **without 10 of the groups** and tested only on those 10. It still scored **0.95 against 0.76** for
  the current model. So it really learnt to match cases to group descriptions, and a new group can
  join without retraining.
- **The "checker" model did not help on unseen groups,** so it stays optional.
- **Duplicate reports.** It finds 97% of true duplicates. It wrongly links "similar but different"
  incidents 8% of the time; the current setting does so 25% of the time.

### Local rewriter: writing the safe public summary on your PC

| System | Identifying details leaked | Invents a city | Accuracy, rated by a judge AI (1–5) |
|---|---|---|---|
| deepseek (hosted, used now) | **15.5%** | 20% | **3.3** |
| gpt-4.1-mini (hosted) | 15.0% | 38% | 3.2 |
| Small model, untrained | 25.9% | 44% | 2.9 |
| **Our trained model (v3)** | **1.7%** | 22% | 2.9 |

- **Privacy: a huge win.** It leaks **9× fewer** identifying details than the hosted AI, and the story
  never leaves your PC.
- **Accuracy: the hosted AI is still better.** Our small model sometimes gets a detail wrong. We say
  so openly.
- **The story behind "v3" (a good viva story).**
  - The judge AI noticed that our first trained model **invented a city** in 63% of summaries.
  - We found the cause **in our own data**: the AI that wrote the training summaries knew which city
    each story was set in, and often wrote it even when the story never said it.
  - Deleting those examples did not fix it (61%).
  - **Repairing them** (removing the made-up city) did: 22%, the same as deepseek.

---

## 5. Did we make a real improvement?

**Yes, clearly:**

- **Privacy detection:** leaks fell from **85%** (today's scanner) to **8%**. That beats the hosted AI
  (11.5%), runs on your own computer, and the story never leaves it. This also answers review
  comment 2.
- **Public summaries:** identifying details leaked fell from **15.5%** (hosted AI) to **1.7%**.
- **Matching:** ranking score up from **0.42 to 0.81**, and it still works for support groups it has
  never seen.
- **Type classification on real stories:** **0.80** against 0.68 for the simple baseline, with no
  hosted AI needed.
- **The dataset itself:** nothing like it exists for Roman Urdu and Urdu harassment reports.
- **The testing:** 1,275 test reports plus a trick exam, where there used to be 30.

**Where we did not win, stated openly:**

- The hosted AI still writes **more accurate** summaries (3.3 against 2.9).
- Multi-task does not beat single-task classification.
- mDeBERTa did not train.
- The tagger flags some safe summaries.

Reporting these makes the work *more* believable, not less.

**The biggest remaining weakness:** the test reports were written by AI. Your hand check of 150
reports (the page is ready: `ml/data/check/check.html`) would fix much of this. A few real reports
written by classmates would fix it further.

---

## 6. How to explain it in your viva (30 seconds)

> "The original system only called hosted LLMs, and its privacy filter was regex that leaked 85% of
> identifying details. We built AwaazBench: about 11,000 trilingual harassment reports with exact
> identifier labels, with an independent test set. We trained four local models. The tagger cuts
> leaks to 8%, better than the hosted LLM's 11.5%. The fine-tuned rewriter leaks 9× less than the
> hosted model, though it is less faithful. The matcher doubles ranking quality, even for unseen
> communities. The classifier beats a TF-IDF baseline on real SafeCity stories. Every model has
> baselines, ablations and multiple seeds. We report what did not work, including a hallucination we
> traced back to our own training data and fixed."

---

## 7. Words you will hear

| Word | Meaning |
|---|---|
| **Baseline** | What we compare against: the old way, or a well-known alternative |
| **Fine-tuning** | Teaching an existing language model our specific task |
| **Train / dev / test** | Textbook / practice tests / final exam |
| **Leak rate** | Share of identifying details that slip through. Lower is better |
| **Privacy recall** | Share of identifying details caught (100% − leak rate). Higher is better |
| **F1** | One score combining "did it find everything" with "were its finds correct" |
| **Zero-shot** | Asking a model to do a task with instructions only, no training |
| **Ablation** | Removing one ingredient to see how much it mattered |
| **Hosted model** | An AI running on a company's servers; your data is sent to them |
| **Adversarial set** | Deliberately tricky test cases |
| **LoRA** | A cheap way to fine-tune a big model by training only small add-on pieces |
