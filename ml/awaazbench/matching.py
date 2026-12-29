"""Community matching and duplicate-report detection: baselines, fine-tuning and evaluation.

    uv run python -m awaazbench.matching match --methods hash bm25 st:BAAI/bge-m3 st:intfloat/multilingual-e5-base
    uv run python -m awaazbench.matching match --train-bi intfloat/multilingual-e5-base --run e5-ft
    uv run python -m awaazbench.matching match --train-ce cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 --first ft:e5-ft --run ce-ft
    uv run python -m awaazbench.matching dupes --methods hash st:BAAI/bge-m3 --train-bi intfloat/multilingual-e5-base --run dup-e5

Matching queries are the gold public summaries (the backend matches on the public text) with relevance
from communities.relevance. Selection mirrors the backend rule: keep communities scoring >= threshold and
within margin of the best, at most top_k; the threshold is tuned on dev only and then applied to test.

--holdout: a quarter of the communities (every 4th) is removed from training and every model is scored only
on those unseen communities. Relevance labels follow a fixed routing rule over 40 communities, so a model
fine-tuned on all 40 can learn that rule for those organisations; the holdout tests whether it generalises
to an organisation it has never seen, which is what happens when a new community joins.
"""

import argparse
import hashlib
import json
import math
import random
import re
import time
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

from .communities import CATALOGUE, matcher_text, relevance

ML = Path(__file__).resolve().parents[1]
DATA = ML / "data" / "awaazbench"
MODELS = ML / "models"
RESULTS = ML / "results" / "matching"
TOP_K, MARGIN = 5, 0.05  # backend defaults (MATCH_TOP_K, MATCH_MARGIN)
CAT = list(CATALOGUE)  # communities in play; --holdout swaps this between the seen and unseen sets
HELD = [c for i, c in enumerate(CATALOGUE) if i % 4 == 3]


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf8")] if path.exists() else []


# ---------------------------------------------------------------- data

def restrict(queries: list[dict], cats: list) -> list[dict]:
    """Relevance over a subset of communities; queries with no fully relevant community in it are dropped."""
    ids = {c.id for c in cats}
    out = []
    for q in queries:
        rels = {i: r for i, r in q["rels"].items() if i in ids}
        if rels and max(rels.values()) == 2:
            out.append({**q, "rels": rels})
    return out


def match_queries(split: str) -> list[dict]:
    out = []
    for r in read(DATA / f"{split}.jsonl") + read(DATA / f"seeded_{split}.jsonl"):
        htype, city = r.get("harassment_type"), r["meta"].get("city")
        if not (htype and city and r.get("summary")):
            continue
        rels = {c.id: relevance(htype, city, r.get("urgency"), c) for c in CATALOGUE}
        if max(rels.values()) == 2:
            out.append({"id": r["id"], "text": r["summary"], "rels": rels, "type": htype, "lang": r["lang"]})
    return out


def dup_pairs(split: str, seed: int = 0) -> list[tuple[str, str, int, str]]:
    """(summary a, summary b, label, kind) with kind in same | near_miss | same_type_city."""
    rows = read(DATA / f"dupes_{split}.jsonl")
    rng = random.Random(seed)
    by_tc: dict[tuple, list[str]] = {}
    for r in rows:
        by_tc.setdefault((r["harassment_type"], r["city"]), []).append(r["base"]["summary"])
    pairs = []
    for r in rows:
        a = r["base"]["summary"]
        pairs.append((a, r["same"]["summary"], 1, "same"))
        pairs.append((a, r["different"]["summary"], 0, "near_miss"))
        others = [s for s in by_tc[(r["harassment_type"], r["city"])] if s != a]
        if others:
            pairs.append((a, rng.choice(others), 0, "same_type_city"))
    return pairs


# ---------------------------------------------------------------- encoders

class HashEmb:
    """Copy of backend/app/embeddings.py HashEmbeddings (the production offline fallback)."""
    DIM = 512
    STOP = set("a an the of and or to in on at for with by from is was were be been her his she he they it this "
               "that as are".split())

    def encode(self, texts: list[str], kind: str = "query") -> np.ndarray:
        out = np.zeros((len(texts), self.DIM), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"[a-z]+", t.lower()):
                if w in self.STOP or len(w) <= 2:
                    continue
                h = int(hashlib.md5(w[:6].encode()).hexdigest(), 16)
                out[i, h % self.DIM] += 1.0 if (h >> 9) & 1 else -1.0
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.toks = [self._tok(d) for d in docs]
        self.avg = sum(map(len, self.toks)) / len(self.toks)
        df = Counter(w for t in self.toks for w in set(t))
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.k1, self.b = k1, b

    @staticmethod
    def _tok(s: str) -> list[str]:
        return [w for w in re.findall(r"[a-z]+", s.lower()) if len(w) > 2]

    def scores(self, q: str) -> np.ndarray:
        qt = self._tok(q)
        out = np.zeros(len(self.toks))
        for i, t in enumerate(self.toks):
            tf = Counter(t)
            for w in qt:
                if w in tf:
                    f = tf[w]
                    out[i] += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(t) / self.avg))
        return out / (out.max() or 1)


class STEmb:
    def __init__(self, name: str):
        from sentence_transformers import SentenceTransformer
        path = MODELS / name[3:] if name.startswith("ft:") else name
        self.name = name
        self.model = SentenceTransformer(str(path), device="cuda")
        self.e5 = "e5" in name.lower()

    def encode(self, texts: list[str], kind: str = "query") -> np.ndarray:
        if self.e5:
            texts = [("query: " if kind == "query" else "passage: ") + t for t in texts]
        return self.model.encode(texts, batch_size=64, normalize_embeddings=True, convert_to_numpy=True,
                                 show_progress_bar=False)


def make_encoder(method: str):
    if method == "hash":
        return HashEmb()
    if method.startswith(("st:", "ft:")):
        return STEmb(method[3:] if method.startswith("st:") else method)
    raise SystemExit(f"unknown encoder {method}")


# ---------------------------------------------------------------- matching eval

def score_matrix(method: str, queries: list[dict], ce=None, first: str | None = None) -> tuple[np.ndarray, float]:
    docs = [matcher_text(c) for c in CAT]
    t0 = time.time()
    if method == "bm25":
        bm = BM25(docs)
        s = np.stack([bm.scores(q["text"]) for q in queries])
    elif method == "ce":
        base, _ = score_matrix(first, queries)
        s = np.full_like(base, -1e9)
        top = np.argsort(-base, axis=1)[:, :10]
        pairs = [(queries[i]["text"], docs[j]) for i in range(len(queries)) for j in top[i]]
        ce_scores = ce.predict(pairs, batch_size=64, show_progress_bar=False)
        ce_scores = 1 / (1 + np.exp(-np.asarray(ce_scores))) if np.asarray(ce_scores).min() < 0 else np.asarray(ce_scores)
        for k, (i, j) in enumerate((i, j) for i in range(len(queries)) for j in top[i]):
            s[i, j] = ce_scores[k]
    else:
        enc = make_encoder(method)
        qv = enc.encode([q["text"] for q in queries], "query")
        dv = enc.encode(docs, "passage")
        s = qv @ dv.T
    return s, 1000 * (time.time() - t0) / max(1, len(queries))


def rank_metrics(s: np.ndarray, queries: list[dict]) -> dict:
    ids = [c.id for c in CAT]
    ndcg, mrr, r5, p1 = [], [], [], []
    for row, q in zip(s, queries):
        order = np.argsort(-row)
        rels = [q["rels"][ids[j]] for j in order]
        ideal = sorted(q["rels"].values(), reverse=True)
        dcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:5]))
        idcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(ideal[:5]))
        ndcg.append(dcg / idcg if idcg else 0)
        first = next((i for i, r in enumerate(rels) if r == 2), None)
        mrr.append(1 / (first + 1) if first is not None else 0)
        n2 = sum(1 for r in q["rels"].values() if r == 2)
        r5.append(sum(1 for r in rels[:5] if r == 2) / n2)
        p1.append(float(rels[0] == 2))
    return {"ndcg@5": round(float(np.mean(ndcg)), 4), "mrr": round(float(np.mean(mrr)), 4),
            "recall@5": round(float(np.mean(r5)), 4), "p@1": round(float(np.mean(p1)), 4)}


def select(row: np.ndarray, threshold: float) -> list[int]:
    best = row.max()
    keep = [j for j in np.argsort(-row)[:TOP_K] if row[j] >= threshold and row[j] >= best - MARGIN]
    return keep


def selection_metrics(s: np.ndarray, queries: list[dict], threshold: float) -> dict:
    ids = [c.id for c in CAT]
    tp = fp = fn = empty = 0
    for row, q in zip(s, queries):
        chosen = {ids[j] for j in select(row, threshold)}
        gold = {i for i, r in q["rels"].items() if r == 2}
        tp += len(chosen & gold)
        fp += len(chosen - gold)
        fn += len(gold - chosen)
        empty += not chosen
    p = tp / (tp + fp) if tp + fp else 0
    r = tp / (tp + fn) if tp + fn else 0
    return {"threshold": round(float(threshold), 4), "precision": round(p, 4), "recall": round(r, 4),
            "f1": round(2 * p * r / (p + r) if p + r else 0, 4), "no_match_rate": round(empty / len(queries), 4)}


def tune_threshold(s: np.ndarray, queries: list[dict]) -> float:
    grid = np.quantile(s, np.linspace(0.5, 0.999, 120))
    return max(grid, key=lambda t: selection_metrics(s, queries, t)["f1"])


# ---------------------------------------------------------------- training

def train_bi(base: str, run: str, examples: list[tuple[str, str, str]], epochs: int = 2, batch: int = 32) -> str:
    """Fine-tune a bi-encoder with MultipleNegativesRankingLoss on (anchor, positive, hard negative)."""
    from datasets import Dataset
    from sentence_transformers import SentenceTransformer, SentenceTransformerTrainer, SentenceTransformerTrainingArguments
    from sentence_transformers.sentence_transformer.losses import MultipleNegativesRankingLoss
    from sentence_transformers.sentence_transformer.training_args import BatchSamplers

    e5 = "e5" in base.lower()
    pre = (lambda t, k: (("query: " if k == "q" else "passage: ") + t)) if e5 else (lambda t, k: t)
    ds = Dataset.from_dict({"anchor": [pre(a, "q") for a, _, _ in examples],
                            "positive": [pre(p, "p") for _, p, _ in examples],
                            "negative": [pre(n, "p") for _, _, n in examples]})
    model = SentenceTransformer(base, device="cuda")
    out = MODELS / run
    args = SentenceTransformerTrainingArguments(
        output_dir=str(out / "ckpt"), num_train_epochs=epochs, per_device_train_batch_size=batch,
        learning_rate=2e-5, warmup_steps=0.1, bf16=True, batch_sampler=BatchSamplers.NO_DUPLICATES,
        save_strategy="no", logging_steps=50, report_to=[], seed=42)
    SentenceTransformerTrainer(model=model, args=args, train_dataset=ds,
                               loss=MultipleNegativesRankingLoss(model)).train()
    model.save(str(out))
    return f"ft:{run}"


def match_training_examples(queries: list[dict], seed: int = 0) -> list[tuple[str, str, str]]:
    rng = random.Random(seed)
    docs = {c.id: matcher_text(c) for c in CAT}
    ex = []
    for q in queries:
        pos = [i for i, r in q["rels"].items() if r == 2]
        neg = [i for i, r in q["rels"].items() if r == 0]
        for p in rng.sample(pos, min(2, len(pos))):
            ex.append((q["text"], docs[p], docs[rng.choice(neg)]))
    return ex


def train_ce(base: str, run: str, queries: list[dict], epochs: int = 2) -> object:
    from datasets import Dataset
    from sentence_transformers.cross_encoder import CrossEncoder, CrossEncoderTrainer, CrossEncoderTrainingArguments
    from sentence_transformers.cross_encoder.losses import BinaryCrossEntropyLoss

    docs = {c.id: matcher_text(c) for c in CAT}
    rng = random.Random(1)
    a, b, y = [], [], []
    for q in queries:
        items = list(q["rels"].items())
        pos = [i for i, r in items if r == 2]
        others = [i for i, r in items if r < 2]
        for cid in pos + rng.sample(others, min(6, len(others))):
            a.append(q["text"])
            b.append(docs[cid])
            y.append(q["rels"][cid] / 2)
    ds = Dataset.from_dict({"query": a, "doc": b, "label": y})
    model = CrossEncoder(base, num_labels=1, device="cuda")
    args = CrossEncoderTrainingArguments(output_dir=str(MODELS / run / "ckpt"), num_train_epochs=epochs,
                                         per_device_train_batch_size=32, learning_rate=2e-5, warmup_steps=0.1,
                                         bf16=True, save_strategy="no", logging_steps=100, report_to=[], seed=42)
    CrossEncoderTrainer(model=model, args=args, train_dataset=ds, loss=BinaryCrossEntropyLoss(model)).train()
    model.save(str(MODELS / run))
    return model


# ---------------------------------------------------------------- commands

def cmd_match(a) -> None:
    global CAT
    train_q, dev_q, test_q = match_queries("train"), match_queries("dev"), match_queries("test")
    if a.holdout:
        CAT = [c for c in CATALOGUE if c not in HELD]
        train_q = restrict(train_q, CAT)
    print(f"queries: train {len(train_q)} dev {len(dev_q)} test {len(test_q)}; communities {len(CAT)}")
    methods = list(a.methods or [])
    ce = None
    if a.train_bi:
        methods.append(train_bi(a.train_bi, a.run, match_training_examples(train_q), epochs=a.epochs))
    if a.train_ce:
        ce = train_ce(a.train_ce, a.run, train_q, epochs=a.epochs)
        methods.append("ce")
    if a.ce:
        from sentence_transformers.cross_encoder import CrossEncoder
        ce = CrossEncoder(a.ce, device="cuda")
        methods.append("ce")
    if a.holdout:  # score only on communities no model was trained on
        CAT = HELD
        dev_q, test_q = restrict(dev_q, HELD), restrict(test_q, HELD)
        print(f"held-out communities {[c.id for c in HELD]}; dev {len(dev_q)} test {len(test_q)} queries")
    results = {}
    for m in methods:
        s_dev, _ = score_matrix(m, dev_q, ce, a.first)
        s_test, ms = score_matrix(m, test_q, ce, a.first)
        t = tune_threshold(s_dev, dev_q)
        name = f"ce[{a.train_ce or a.ce}]<-{a.first}" if m == "ce" else m
        results[name] = {"ranking": rank_metrics(s_test, test_q), "selection_tuned_on_dev": selection_metrics(s_test, test_q, t),
                         "ms_per_query": round(ms, 2)}
        if m.startswith("st:") and "bge-m3" in m:  # the production configuration, untuned
            results[name]["selection_production_threshold_0.50"] = selection_metrics(s_test, test_q, 0.50)
        print(name, results[name])
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"match_{a.run}.json").write_text(json.dumps(results, indent=2), encoding="utf8")


def pair_scores(method: str, pairs) -> np.ndarray:
    enc = make_encoder(method)
    va = enc.encode([p[0] for p in pairs])
    vb = enc.encode([p[1] for p in pairs])
    return (va * vb).sum(1)


def cmd_dupes(a) -> None:
    train_p, dev_p, test_p = dup_pairs("train"), dup_pairs("dev"), dup_pairs("test")
    print(f"pairs: train {len(train_p)} dev {len(dev_p)} test {len(test_p)}")
    methods = list(a.methods or [])
    if a.train_bi:
        methods.append(train_bi(a.train_bi, a.run, dup_training_examples(), epochs=a.epochs))
    results = {}
    for m in methods:
        sd, st = pair_scores(m, dev_p), pair_scores(m, test_p)
        yd, yt = np.array([p[2] for p in dev_p]), np.array([p[2] for p in test_p])
        grid = np.quantile(sd, np.linspace(0.05, 0.995, 200))
        t = max(grid, key=lambda g: f1_score(yd, sd >= g))
        kinds = np.array([p[3] for p in test_p])
        res = {"roc_auc": round(roc_auc_score(yt, st), 4), "pr_auc": round(average_precision_score(yt, st), 4),
               "threshold_tuned_on_dev": round(float(t), 4), "f1": round(f1_score(yt, st >= t), 4),
               "false_link_rate_near_miss": round(float((st[kinds == "near_miss"] >= t).mean()), 4),
               "false_link_rate_same_type_city": round(float((st[kinds == "same_type_city"] >= t).mean()), 4),
               "recall_same": round(float((st[kinds == "same"] >= t).mean()), 4)}
        prod = {"hash": 0.45}.get(m, 0.84 if "bge-m3" in m else None)  # backend DUPLICATE_THRESHOLD(_HASH)
        if prod is not None:
            res["at_production_threshold"] = {"threshold": prod, "f1": round(f1_score(yt, st >= prod), 4),
                                              "recall_same": round(float((st[kinds == "same"] >= prod).mean()), 4),
                                              "false_link_rate_near_miss": round(float((st[kinds == "near_miss"] >= prod).mean()), 4)}
        results[m] = res
        print(m, res)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"dupes_{a.run}.json").write_text(json.dumps(results, indent=2), encoding="utf8")


def dup_training_examples() -> list[tuple[str, str, str]]:
    rows = read(DATA / "dupes_train.jsonl")
    ex = [(r["base"]["summary"], r["same"]["summary"], r["different"]["summary"]) for r in rows]
    return ex + [(r["same"]["summary"], r["base"]["summary"], r["different"]["summary"]) for r in rows]


def cmd_joint(a) -> None:
    """One encoder for both jobs (the backend has one embedder for matching and duplicates): train on the
    matching and the duplicate examples together, then score it on both tasks like the single-task models."""
    ex = match_training_examples(match_queries("train")) + dup_training_examples()
    random.Random(0).shuffle(ex)
    m = train_bi(a.train_bi, a.run, ex, epochs=a.epochs)
    a.train_bi, a.methods = None, [m]
    cmd_match(a)
    cmd_dupes(a)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["match", "dupes", "joint"])
    p.add_argument("--run", default="baselines")
    p.add_argument("--methods", nargs="*")
    p.add_argument("--train-bi")
    p.add_argument("--train-ce")
    p.add_argument("--ce", help="zero-shot cross-encoder reranker")
    p.add_argument("--first", default="st:intfloat/multilingual-e5-base", help="first stage for reranking")
    p.add_argument("--epochs", type=int, default=2)
    p.add_argument("--holdout", action="store_true", help="train without a quarter of the communities, test on them only")
    a = p.parse_args()
    {"match": cmd_match, "dupes": cmd_dupes, "joint": cmd_joint}[a.task](a)


if __name__ == "__main__":
    main()
