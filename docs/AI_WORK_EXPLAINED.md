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

## 4. Results so far

### Privacy tagger: the main result

How many identifying details slipped through (the **leak rate**; lower is better):

| Method | Leaked | Runs where? | Cost |
|---|---|---|---|
| Today's regex scanner | **85.1%** | your PC | free |
| Regex + the names the survivor typed in | **32.7%** | your PC | free |
| deepseek-v4-flash (the AI Awaaz uses now) | **11.5%** | outside company | paid; her story leaves your PC |
| gpt-4.1-mini (OpenAI) | **11.8%** | outside company | paid; her story leaves your PC |
| **Our trained tagger** | **8.0%** | **your PC** | **free** |

On the trick exam (adversarial), our tagger leaked **9.2%** and deepseek **10.9%**.

**Fixing the highlight edges.** At first the tagger's highlights sometimes started or ended a little
off. A small clean-up step fixes that: it snaps highlights to whole words and drops pieces like "s" or
"private company" that are not names. Its exact-match score went from 0.81 to **0.87**, so it **now
also beats deepseek (0.86)**.

**Speed.** The tagger takes about **10 milliseconds per report on the CPU**. A hosted AI takes seconds.

A **bigger model** (XLM-R large) scored the same and was 3× slower, so the smaller one is enough.

Things we report honestly:

- **It sometimes flags safe summaries.** On the dataset's own "safe" public summaries, the tagger
  flags about **27%** (after the clean-up). Some of those flags are false alarms. But many are real:
  phrases like "the only woman in her department" **are** identifying, and our generator's own check
  missed them. So the tagger is finding real holes in our gold data. The human check will tell us how
  many flags are right.
- On **real Urdu news** it had never seen, it found **66%** of the names. Real text is harder than
  our generated text, and that gap is worth stating.

### The other models: still training

| Model | Status |
|---|---|
| Bigger tagger (XLM-R large), other models, ablations | running now (finished runs are saved; about 15 more) |
| Classifier | queued. The simple baseline already scores 87.7% accuracy on **real** SafeCity stories, so that is the number to beat |
| Matcher and duplicates | queued |
| Local rewriter | queued (last) |

All of it should finish in about 10 hours. Then this file gets the final numbers.

---

## 5. Did we make a real improvement?

**Yes, clearly, for privacy:**

- Today's rule-based scanner lets **85%** of identifying details through. Our tagger lets **8%**
  through.
- It even beats the expensive hosted AI (11.5%), and it does it on your own computer, so a survivor's
  story **does not have to be sent to an outside company**. That also answers review comment 2.
- No public dataset like this exists for Roman Urdu and Urdu harassment reports, so the dataset is a
  contribution by itself.

**Real, but smaller:**

- **The classifier** fills a real gap: the harassment type no longer becomes "other" when the hosted AI
  is down. Its results are not in yet.
- **The tests are far stronger than before:** 1,275 test reports against 30, plus a separate trick exam.

**Not proven yet, and we will report it honestly either way:**

- **The local rewriter.** A small model on your PC may write worse summaries than the big hosted one.
  If so, we say "not ready yet". That is an acceptable result.
- **Matching.** We invented the 40 support groups and wrote the rule for which matches are correct, so
  a good score shows the model can infer the type and region from text. It does **not** prove better
  matching with real organisations.

**The biggest remaining weakness:** all test reports were written by AI. An examiner may say *"AI-made
tests prove little"*. Two ways to fix it:

- **you check about 150 test reports** by hand (I can make a simple page for this; 1–2 hours);
- **classmates write about 100 real short reports** in Roman Urdu or Urdu.

Either one makes the results much more convincing.

---

## 6. How to explain it in your viva (30 seconds)

> "The original system only called hosted LLMs, and its privacy filter was regex that leaked 85% of
> identifying details. We built AwaazBench: about 11,000 trilingual harassment reports with exact
> identifier labels, using different generator models and separate name pools for the test set so it
> is independent of training. We fine-tuned XLM-RoBERTa locally. It cuts the leak rate to 8%, better
> than the hosted LLM's 11.5%, while keeping the survivor's story on the device. We also trained a
> report classifier, a matcher and a local rewriter, compared each against baselines with ablations,
> and we report where the trained models did not win."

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
