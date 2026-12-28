#!/usr/bin/env bash
# Every experiment behind the AwaazBench results, in the order they were run.
# Usage (from ml/):  bash scripts/run_experiments.sh [section ...]
# Sections: baselines tagger classifier matching dupes rewriter. With no argument, all of them run.
# Results land in ml/results/<task>/*.json; ml/results/REPORT.md is built by `python -m awaazbench.report`.
set -uo pipefail
cd "$(dirname "$0")/.."
# run <result file> <module> [args...]: skips a run whose result already exists, and a failed run is
# logged without stopping the queue (one broken model must not cost the night's other experiments).
run() {
  local out="$1"; shift
  if [ -e "$out" ]; then echo "=== skip (done): $out"; return 0; fi
  echo ">>> $*"
  uv run python -m "$@" || echo "!!! FAILED: $*"
}
want() { [ $# -eq 0 ] || [[ " ${SECTIONS} " == *" $1 "* ]]; }
SECTIONS="${*:-baselines tagger classifier matching dupes rewriter}"

if want baselines; then
  # Identifier detection without training: the production scanner, the scanner given the survivor's
  # own entities (best case for today's pipeline), and two zero-shot hosted LLMs.
  run results/baselines/regex__test.json awaazbench.baselines --split test --methods regex regex_known \
      llm:deepseek/deepseek-v4-flash llm:openai/gpt-4.1-mini
  run results/baselines/regex__adversarial.json awaazbench.baselines --split adversarial --files data/awaazbench/adversarial.jsonl \
      --methods regex regex_known llm:deepseek/deepseek-v4-flash llm:openai/gpt-4.1-mini
fi

if want tagger; then
  # Model comparison (all sources, 5 epochs)
  run results/tagger/xlmr-base.json awaazbench.tagger --run xlmr-base --model xlm-roberta-base --save
  run results/tagger/xlmr-large.json awaazbench.tagger --run xlmr-large --model xlm-roberta-large --lr 1.5e-5 --batch 8
  run results/tagger/mdeberta-base.json awaazbench.tagger --run mdeberta-base --model microsoft/mdeberta-v3-base
  run results/tagger/muril-base.json awaazbench.tagger --run muril-base --model google/muril-base-cased
  run results/tagger/mbert-base.json awaazbench.tagger --run mbert-base --model bert-base-multilingual-cased
  # Reliability: the main configuration with two more seeds
  run results/tagger/xlmr-base-seed1.json awaazbench.tagger --run xlmr-base-seed1 --seed 1
  run results/tagger/xlmr-base-seed2.json awaazbench.tagger --run xlmr-base-seed2 --seed 2
  # Ablation: training data sources
  run results/tagger/abl-synthetic-only.json awaazbench.tagger --run abl-synthetic-only --sources synthetic
  run results/tagger/abl-no-urdu-ner.json awaazbench.tagger --run abl-no-urdu-ner --sources synthetic seeded
  run results/tagger/abl-no-synthetic.json awaazbench.tagger --run abl-no-synthetic --sources seeded urdu_ner
  # Learning curve (AwaazBench records; Urdu NER kept)
  for n in 500 1000 2500 5000; do run results/tagger/lc-$n.json awaazbench.tagger --run lc-$n --train-size $n; done
  # Cross-lingual transfer: train without some languages, test on all
  run results/tagger/xl-en-only.json awaazbench.tagger --run xl-en-only --train-langs en
  run results/tagger/xl-no-urdu-script.json awaazbench.tagger --run xl-no-urdu-script --train-langs en roman_ur mixed --sources synthetic seeded
fi

if want classifier; then
  run results/classifier/cls-tfidf.json awaazbench.classifier --run cls-tfidf --baseline tfidf
  run results/classifier/cls-xlmr-base.json awaazbench.classifier --run cls-xlmr-base --save
  run results/classifier/cls-xlmr-base-seed1.json awaazbench.classifier --run cls-xlmr-base-seed1 --seed 1
  run results/classifier/cls-xlmr-base-seed2.json awaazbench.classifier --run cls-xlmr-base-seed2 --seed 2
  run results/classifier/cls-type-only.json awaazbench.classifier --run cls-type-only --tasks type
  run results/classifier/cls-urgency-only.json awaazbench.classifier --run cls-urgency-only --tasks urgency
  run results/classifier/cls-no-real.json awaazbench.classifier --run cls-no-real --sources synthetic seeded
  run results/classifier/cls-real-only.json awaazbench.classifier --run cls-real-only --sources safecity --tasks type
  run results/classifier/cls-mdeberta.json awaazbench.classifier --run cls-mdeberta --model microsoft/mdeberta-v3-base
fi

if want matching; then
  run results/matching/match_baselines.json awaazbench.matching match --run baselines --methods hash bm25 st:BAAI/bge-m3 \
      st:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 st:intfloat/multilingual-e5-base
  run results/matching/match_match-e5-ft.json awaazbench.matching match --run match-e5-ft --train-bi intfloat/multilingual-e5-base
  run results/matching/match_match-minilm-ft.json awaazbench.matching match --run match-minilm-ft --train-bi sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
  run results/matching/match_rerank-zeroshot.json awaazbench.matching match --run rerank-zeroshot --ce BAAI/bge-reranker-v2-m3 --first ft:match-e5-ft
  run results/matching/match_rerank-ft.json awaazbench.matching match --run rerank-ft --train-ce cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 --first ft:match-e5-ft
fi

if want dupes; then
  run results/matching/dupes_dup-baselines.json awaazbench.matching dupes --run dup-baselines --methods hash st:BAAI/bge-m3 \
      st:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 st:intfloat/multilingual-e5-base
  run results/matching/dupes_dup-e5-ft.json awaazbench.matching dupes --run dup-e5-ft --train-bi intfloat/multilingual-e5-base
fi

if want rewriter; then
  run results/rewriter/hosted-deepseek-v4-flash.json awaazbench.rewriter eval --system hosted:deepseek/deepseek-v4-flash --run hosted-deepseek-v4-flash
  run results/rewriter/hosted-gpt-4.1-mini.json awaazbench.rewriter eval --system hosted:openai/gpt-4.1-mini --run hosted-gpt-4.1-mini
  run results/rewriter/qwen3-4b-zeroshot.json awaazbench.rewriter eval --system base:Qwen/Qwen3-4B-Instruct-2507 --run qwen3-4b-zeroshot
  # ~400 training tokens/s on the 5070 Ti, so 3k examples x 1 epoch (about 1.5 h) rather than the full set
  run models/rewriter-qwen3-4b-lora/adapter awaazbench.rewriter train --run qwen3-4b-lora --train-size 3000 --epochs 1
  run results/rewriter/qwen3-4b-lora.json awaazbench.rewriter eval --system local:qwen3-4b-lora --run qwen3-4b-lora
  # hallucination / missing facts / leftover identifiers, same 150 reports for every system, external judge
  run results/rewriter/judge.json awaazbench.judge --runs hosted-deepseek-v4-flash hosted-gpt-4.1-mini \
      qwen3-4b-zeroshot qwen3-4b-lora
fi
