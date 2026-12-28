"""Finalise AwaazBench after generation: de-duplicate, remove train/test near-duplicates, write statistics.

    uv run python -m awaazbench.finalize

1. Records with a repeated id keep their first copy (parallel resumable runs can overlap).
2. Any dev / test / adversarial record whose text has cosine >= NEAR_DUP to some training record is
   removed, so evaluation never rewards memorising a training example (multilingual MiniLM embeddings).
3. Statistics for the dataset card go to data/awaazbench/stats.json.
"""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parents[1] / "data" / "awaazbench"
NEAR_DUP = 0.90
EVAL_FILES = ["dev.jsonl", "seeded_dev.jsonl", "test.jsonl", "seeded_test.jsonl", "adversarial.jsonl"]
TRAIN_FILES = ["train.jsonl", "seeded_train.jsonl"]


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf8")] if path.exists() else []


def write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def dedupe_ids() -> dict:
    removed = {}
    for name in TRAIN_FILES + EVAL_FILES:
        rows = read(DATA / name)
        seen, keep = set(), []
        for r in rows:
            if r["id"] not in seen:
                seen.add(r["id"])
                keep.append(r)
        if len(keep) != len(rows):
            write(DATA / name, keep)
        removed[name] = len(rows) - len(keep)
    return removed


def near_duplicates() -> dict:
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    train = [r["text"] for name in TRAIN_FILES for r in read(DATA / name)]
    tv = model.encode(train, batch_size=128, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    out = {}
    for name in EVAL_FILES:
        rows = read(DATA / name)
        if not rows:
            continue
        ev = model.encode([r["text"] for r in rows], batch_size=128, normalize_embeddings=True, convert_to_numpy=True,
                          show_progress_bar=False)
        best = np.zeros(len(rows))
        for i in range(0, len(tv), 4096):
            best = np.maximum(best, (ev @ tv[i : i + 4096].T).max(1))
        keep = [r for r, b in zip(rows, best) if b < NEAR_DUP]
        out[name] = {"removed": len(rows) - len(keep), "max_similarity_p99": round(float(np.quantile(best, 0.99)), 4)}
        if len(keep) != len(rows):
            write(DATA / name, keep)
    return out


def stats() -> dict:
    s: dict = {"splits": {}}
    for name in TRAIN_FILES + EVAL_FILES:
        rows = read(DATA / name)
        if not rows:
            continue
        labels = Counter(sp["label"] for r in rows for sp in r["spans"])
        s["splits"][name.removesuffix(".jsonl")] = {
            "records": len(rows),
            "lang": dict(Counter(r["lang"] for r in rows)),
            "harassment_type": dict(Counter(r.get("harassment_type") or "unknown" for r in rows)),
            "urgency": dict(Counter(r.get("urgency") or "unknown" for r in rows)),
            "generator": dict(Counter(r["meta"]["model"] for r in rows)),
            "spans": sum(labels.values()),
            "span_labels": dict(labels.most_common()),
            "records_without_spans": sum(1 for r in rows if not r["spans"]),
            "mean_words": round(float(np.mean([len(r["text"].split()) for r in rows])), 1),
            "spans_added_by_annotator": sum(r["meta"].get("spans_added_by_annotator", 0) for r in rows),
        }
    rej: dict = defaultdict(Counter)
    attempts: Counter = Counter()
    for f in DATA.glob("*.rejects.jsonl"):
        for line in f.open(encoding="utf8"):
            r = json.loads(line)
            rej[r["model"]][r["reason"].split(":")[0]] += 1
            attempts[r["model"]] += 1
    accepted = Counter(r["meta"]["model"] for name in TRAIN_FILES + EVAL_FILES for r in read(DATA / name))
    s["generation"] = {m: {"accepted": accepted[m], "rejected_attempts": attempts[m],
                           "acceptance_per_attempt": round(accepted[m] / max(1, accepted[m] + attempts[m]), 4),
                           "top_rejection_reasons": dict(rej[m].most_common(6))} for m in sorted(set(accepted) | set(attempts))}
    return s


def main() -> None:
    result = {"duplicate_ids_removed": dedupe_ids(), "near_duplicates_removed": near_duplicates()}
    result.update(stats())
    (DATA / "stats.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    for k, v in result["splits"].items():
        print(f"{k:20s} {v['records']:6d} records, {v['spans']:6d} spans, langs {v['lang']}")
    print("near-duplicates removed:", result["near_duplicates_removed"])


if __name__ == "__main__":
    main()
