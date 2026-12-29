"""Confidence intervals and paired significance tests for the AwaazBench results (review comment 15).

Every headline comparison is recomputed from per-item outcomes, so it can be tested rather than asserted:
- 95% confidence intervals by a cluster bootstrap that resamples whole documents (identifiers in one report are
  not independent, so resampling identifiers would make the intervals too narrow);
- paired tests where two systems are scored on the same items: an exact McNemar test for yes/no outcomes
  (identifier protected, document leaky, prediction correct) and a paired bootstrap for differences of means;
- component ablations stated as paired comparisons of the system with and without one component.

    uv run python -m awaazbench.significance            # all sections
    uv run python -m awaazbench.significance pii matching
-> results/significance.json (REPORT.md picks it up)

Inputs are the per-document predictions saved by the experiments (results/baselines/predictions/, the rewriter
outputs, the narrative-extraction flags) and the saved models, which are re-run here (no training).
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from .metrics import S, protected_flags

ML = Path(__file__).resolve().parents[1]
DATA = ML / "data" / "awaazbench"
RES = ML / "results"
B = 2000  # bootstrap resamples
SEED = 13


def read(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.open(encoding="utf8")] if p.exists() else []


# ---------------------------------------------------------------- statistics

def ratio_ci(units: list[tuple[float, float]], b: int = B, seed: int = SEED) -> dict:
    """Ratio of sums (e.g. identifiers protected / identifiers) with a document-level bootstrap 95% CI."""
    num = np.array([u[0] for u in units], float)
    den = np.array([u[1] for u in units], float)
    est = num.sum() / max(den.sum(), 1e-9)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(units), size=(b, len(units)))
    boots = num[idx].sum(1) / np.maximum(den[idx].sum(1), 1e-9)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"value": round(float(est), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)], "n_docs": len(units)}


def paired_ratio_diff(a: list[tuple[float, float]], b_: list[tuple[float, float]], b: int = B, seed: int = SEED) -> dict:
    """Difference A - B of two ratios measured on the same documents; bootstrap CI and two-sided p-value."""
    na, da = np.array([u[0] for u in a], float), np.array([u[1] for u in a], float)
    nb, db = np.array([u[0] for u in b_], float), np.array([u[1] for u in b_], float)
    est = na.sum() / max(da.sum(), 1e-9) - nb.sum() / max(db.sum(), 1e-9)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(b, len(a)))
    diffs = na[idx].sum(1) / np.maximum(da[idx].sum(1), 1e-9) - nb[idx].sum(1) / np.maximum(db[idx].sum(1), 1e-9)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p = 2 * min((diffs <= 0).mean(), (diffs >= 0).mean())
    return {"diff": round(float(est), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)],
            "p_bootstrap": round(float(min(1.0, max(p, 1 / b))), 4)}


def _f1(t: np.ndarray) -> np.ndarray:
    tp, fp, fn = t[..., 0], t[..., 1], t[..., 2]
    return 2 * tp / np.maximum(2 * tp + fp + fn, 1e-9)


def f1_ci(rows: list[tuple[int, int, int]], b: int = B, seed: int = SEED) -> dict:
    """Entity F1 from summed (tp, fp, fn), with a document-level bootstrap 95% CI."""
    t = np.array(rows, float)
    idx = np.random.default_rng(seed).integers(0, len(t), size=(b, len(t)))
    boots = _f1(t[idx].sum(1))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"value": round(float(_f1(t.sum(0))), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)]}


def f1_diff(a: list[tuple[int, int, int]], b_: list[tuple[int, int, int]], b: int = B, seed: int = SEED) -> dict:
    ta, tb = np.array(a, float), np.array(b_, float)
    idx = np.random.default_rng(seed).integers(0, len(ta), size=(b, len(ta)))
    d = _f1(ta[idx].sum(1)) - _f1(tb[idx].sum(1))
    lo, hi = np.percentile(d, [2.5, 97.5])
    p = 2 * min((d <= 0).mean(), (d >= 0).mean())
    return {"diff": round(float(_f1(ta.sum(0)) - _f1(tb.sum(0))), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)],
            "p_bootstrap": round(float(min(1.0, max(p, 1 / b))), 4)}


def mean_diff(a: list[float], b_: list[float], b: int = B, seed: int = SEED) -> dict:
    """Paired difference of means (per-item scores of two systems on the same items)."""
    d = np.array(a, float) - np.array(b_, float)
    rng = np.random.default_rng(seed)
    boots = d[rng.integers(0, len(d), size=(b, len(d)))].mean(1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    p = 2 * min((boots <= 0).mean(), (boots >= 0).mean())
    return {"diff": round(float(d.mean()), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)],
            "p_bootstrap": round(float(min(1.0, max(p, 1 / b))), 4), "n": len(d)}


def mcnemar(a: list[bool], b_: list[bool]) -> dict:
    """Exact McNemar test on paired yes/no outcomes: only items where the two systems disagree carry information."""
    a_only = sum(1 for x, y in zip(a, b_) if x and not y)
    b_only = sum(1 for x, y in zip(a, b_) if y and not x)
    n = a_only + b_only
    k = min(a_only, b_only)
    p = 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2**n)
    return {"a_only": a_only, "b_only": b_only, "p_exact": float(f"{p:.3g}"), "n_items": len(a)}


def sig(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


# ---------------------------------------------------------------- 1. multilingual PII detection

def _preds_file(name: str, split: str) -> dict[str, list[S]]:
    rows = read(RES / "baselines" / "predictions" / f"{name}__{split}.jsonl")
    return {r["id"]: [S(a, b, lab) for a, b, lab in r["spans"]] for r in rows}


def pii() -> dict:
    from .postprocess import clean
    from .tagger import Tagger, decode

    sets = {"test": read(DATA / "test.jsonl") + read(DATA / "seeded_test.jsonl"), "adversarial": read(DATA / "adversarial.jsonl")}
    tagger = Tagger(ML / "models" / "tagger-xlmr-base" / "final", postprocess=False, o_threshold=None)
    out: dict = {}
    for split, recs in sets.items():
        texts = [r["text"] for r in recs]
        raw = []
        for i in range(0, len(texts), 32):
            rs, ds, lg = tagger.logits(texts[i:i + 32])
            raw += decode(rs, ds, lg)
        systems = {
            "regex": _preds_file("regex", split),
            "regex_known": _preds_file("regex_known", split),
            "deepseek_zero_shot": _preds_file("llm_deepseek_deepseek-v4-flash", split),
            "gpt41mini_zero_shot": _preds_file("llm_openai_gpt-4.1-mini", split),
            "tagger_raw": {r["id"]: p for r, p in zip(recs, raw)},
            "tagger": {r["id"]: clean(r["text"], p) for r, p in zip(recs, raw)},
        }
        systems = {k: v for k, v in systems.items() if len(v) == len(recs)}
        flags = {k: [protected_flags(r["text"], [S(s["start"], s["end"], s["label"]) for s in r["spans"]], v[r["id"]])
                     for r in recs] for k, v in systems.items()}
        units = {k: [(sum(f), len(f)) for f in fl] for k, fl in flags.items()}
        strict = {}  # per document (tp, fp, fn) of exact-match entities
        for k, v in systems.items():
            rows = []
            for r in recs:
                g = {S(s["start"], s["end"], s["label"]) for s in r["spans"]}
                pr = set(v[r["id"]])
                rows.append((len(g & pr), len(pr - g), len(g - pr)))
            strict[k] = rows
        part = {"privacy_recall": {k: ratio_ci(u) for k, u in units.items()},
                "docs_fully_protected": {k: ratio_ci([(float(all(f)), 1.0) for f in fl]) for k, fl in flags.items()},
                "by_lang": {}}
        for lang in ("en", "roman_ur", "ur", "mixed"):
            ix = [i for i, r in enumerate(recs) if r["lang"] == lang]
            part["by_lang"][lang] = {k: ratio_ci([u[i] for i in ix]) for k, u in units.items()}
        flat = {k: [x for f in fl for x in f] for k, fl in flags.items()}
        part["strict_f1"] = {k: f1_ci(v) for k, v in strict.items()}
        part["comparisons"] = {}
        for a, b, why in [("tagger", "deepseek_zero_shot", "trained local tagger vs the hosted production LLM"),
                          ("tagger", "gpt41mini_zero_shot", "trained local tagger vs a second hosted LLM"),
                          ("tagger", "regex", "trained tagger vs the production regex scanner"),
                          ("tagger", "tagger_raw", "ablation: post-processing on vs off (recall)"),
                          ("regex_known", "regex", "ablation: giving the scanner the survivor's own names")]:
            if a in flat and b in flat:
                part["comparisons"][f"{a} vs {b}"] = {"question": why, "recall_diff": paired_ratio_diff(units[a], units[b]),
                                                     "mcnemar_identifiers": mcnemar(flat[a], flat[b]),
                                                     "strict_f1_diff": f1_diff(strict[a], strict[b])}
        out[split] = part
    return out


# ---------------------------------------------------------------- 2. drafting: public summary

def rewriter() -> dict:
    from . import validate
    from .schema import Span

    recs = {r["id"]: r for r in read(DATA / "test.jsonl") + read(DATA / "seeded_test.jsonl")}
    systems = {}
    for run in ("hosted-deepseek-v4-flash", "hosted-gpt-4.1-mini", "qwen3-4b-zeroshot", "qwen3-4b-lora", "qwen3-4b-lora-v2", "qwen3-4b-lora-v3"):
        rows = {o["id"]: o["output"] for o in read(RES / "rewriter" / "outputs" / f"{run}__test.jsonl")}
        if rows:
            systems[run] = rows
    ids = sorted(set.intersection(*(set(v) for v in systems.values())) & set(recs))
    per = {}
    for run, outs in systems.items():
        leaky, units, city = [], [], []
        for i in ids:
            r = recs[i]
            spans = [Span(**s) for s in r["spans"]]
            found = validate.leaks(outs[i], spans, [tuple(e) for e in r["meta"].get("given_entities", [])])
            leaky.append(bool(found))
            units.append((len(found), len(spans)))
            city.append(bool(validate.ungrounded_cities(r["text"], outs[i])))
        per[run] = {"leaky": leaky, "units": units, "city": city}
    out = {"n_docs": len(ids), "identifier_leak_rate": {k: ratio_ci(v["units"]) for k, v in per.items()},
           "docs_with_leak": {k: ratio_ci([(float(x), 1.0) for x in v["leaky"]]) for k, v in per.items()},
           "invented_city": {k: ratio_ci([(float(x), 1.0) for x in v["city"]]) for k, v in per.items()}, "comparisons": {}}
    for a, b, metric, why in [
        ("qwen3-4b-lora-v3", "hosted-deepseek-v4-flash", "leaky", "local fine-tuned rewriter vs the hosted production drafter"),
        ("qwen3-4b-lora-v3", "qwen3-4b-zeroshot", "leaky", "ablation: LoRA fine-tuning on vs off (same base model)"),
        ("qwen3-4b-lora-v3", "qwen3-4b-lora", "city", "ablation: repaired training targets (v3) vs original targets (v1)"),
        ("qwen3-4b-lora-v3", "qwen3-4b-lora-v2", "city", "ablation: repairing vs dropping the flawed targets"),
        ("qwen3-4b-lora-v3", "hosted-deepseek-v4-flash", "city", "invented cities: v3 vs the hosted production drafter")]:
        if a in per and b in per:
            out["comparisons"][f"{a} vs {b} ({metric})"] = {"question": why, "mcnemar_docs": mcnemar(per[a][metric], per[b][metric]),
                                                           "rate_a": round(float(np.mean(per[a][metric])), 4),
                                                           "rate_b": round(float(np.mean(per[b][metric])), 4)}
    judge = RES / "rewriter" / "judge_items.json"
    if judge.exists():
        items = json.loads(judge.read_text(encoding="utf8"))
        scores = {run: {i: v["faithfulness"] for i, v in d.items() if isinstance(v.get("faithfulness"), (int, float))}
                  for run, d in items.items()}
        out["judge_faithfulness"] = {}
        for a, b in [("qwen3-4b-lora-v3", "hosted-deepseek-v4-flash"), ("qwen3-4b-lora-v3", "qwen3-4b-zeroshot")]:
            if a in scores and b in scores:
                common = sorted(set(scores[a]) & set(scores[b]))
                out["judge_faithfulness"][f"{a} vs {b}"] = {
                    "mean_a": round(float(np.mean([scores[a][i] for i in common])), 3),
                    "mean_b": round(float(np.mean([scores[b][i] for i in common])), 3),
                    **mean_diff([scores[a][i] for i in common], [scores[b][i] for i in common])}
    return out


# ---------------------------------------------------------------- 3. report classifier

def classifier() -> dict:
    from sklearn.metrics import f1_score

    from .classifier import TASKS, Classifier, fit_tfidf, load, targets

    real = [r for r in read(DATA / "real" / "safecity.jsonl") if r["split"] == "test"]
    synth = read(DATA / "test.jsonl")
    clf = Classifier(ML / "models" / "classifier-cls-xlmr-base")
    vec, lr = fit_tfidf(load("train", ["synthetic", "seeded", "safecity"]), "type")
    out = {}
    for name, recs in (("real_safecity_test", real), ("synthetic_test", synth)):
        y = targets(recs, "type")
        keep = y != -100
        recs = [r for r, k in zip(recs, keep) if k]
        y = y[keep]
        xp = []
        for i in range(0, len(recs), 64):
            xp += [TASKS["type"].index(p["harassment_type"]) for p in clf([r["text"] for r in recs[i:i + 64]])]
        xp = np.array(xp)
        tp = lr.predict(vec.transform([r["text"] for r in recs]))
        present = sorted(set(y))  # macro-F1 over the classes present in the gold labels, as in classifier.scores()

        def mf1(yy, pp):
            return f1_score(yy, pp, labels=present, average="macro", zero_division=0)

        rng = np.random.default_rng(SEED)
        idx = rng.integers(0, len(y), size=(B, len(y)))
        f_x = [mf1(y[i], xp[i]) for i in idx[:1000]]
        f_t = [mf1(y[i], tp[i]) for i in idx[:1000]]
        d = np.array(f_x) - np.array(f_t)
        out[name] = {
            "n": len(y),
            "accuracy": {"xlmr": ratio_ci([(float(a == b), 1.0) for a, b in zip(xp, y)]),
                         "tfidf": ratio_ci([(float(a == b), 1.0) for a, b in zip(tp, y)])},
            "macro_f1": {"xlmr": round(float(mf1(y, xp)), 4), "tfidf": round(float(mf1(y, tp)), 4),
                         "diff_ci95": [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)],
                         "p_bootstrap": round(float(max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / 1000)), 4)},
            "mcnemar_correct": mcnemar(list(xp == y), list(tp == y)),
        }
    return out


# ---------------------------------------------------------------- 4. community matching

def matching() -> dict:
    from . import matching as M

    queries = M.match_queries("test")
    rows = {}
    for name, method, ce, first in [("bge-m3 (production)", "st:BAAI/bge-m3", None, None),
                                    ("e5 fine-tuned", "ft:match-e5-ft", None, None),
                                    ("e5 fine-tuned + reranker", "ce", "rerank-ft", "ft:match-e5-ft")]:
        model = None
        if ce:
            from sentence_transformers.cross_encoder import CrossEncoder
            model = CrossEncoder(str(M.MODELS / ce), device="cuda")
        s, _ = M.score_matrix(method, queries, model, first)
        rows[name] = [M.rank_metrics(s[i:i + 1], queries[i:i + 1]) for i in range(len(queries))]
    out = {"n_queries": len(queries), "ndcg@5": {}, "p@1": {}, "comparisons": {}}
    for k, v in rows.items():
        out["ndcg@5"][k] = ratio_ci([(r["ndcg@5"], 1.0) for r in v])
        out["p@1"][k] = ratio_ci([(r["p@1"], 1.0) for r in v])
    for a, b, why in [("e5 fine-tuned", "bge-m3 (production)", "contrastive fine-tuning vs the production encoder"),
                      ("e5 fine-tuned + reranker", "e5 fine-tuned", "ablation: cross-encoder reranker on vs off")]:
        out["comparisons"][f"{a} vs {b}"] = {
            "question": why, "ndcg@5": mean_diff([r["ndcg@5"] for r in rows[a]], [r["ndcg@5"] for r in rows[b]]),
            "mcnemar_p@1": mcnemar([r["p@1"] == 1.0 for r in rows[a]], [r["p@1"] == 1.0 for r in rows[b]])}
    return out


# ---------------------------------------------------------------- 5. privacy gate components

def gate() -> dict:
    """Which component of the public-text gate catches leaks, on real hosted drafts (scripts/eval_narrative_extraction.py)."""
    p = RES / "tagger" / "narrative_extraction_flags.json"
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf8"))
    out = {}
    for system, d in data.items():
        leaky = d["leaky"]
        cfg = d["flags"]
        part = {"n_drafts": len(leaky), "n_leaky": sum(leaky), "catch_rate": {}, "false_flag_rate": {}, "comparisons": {}}
        for name, f in cfg.items():
            caught = [x for x, lk in zip(f, leaky) if lk]
            clean = [x for x, lk in zip(f, leaky) if not lk]
            part["catch_rate"][name] = ratio_ci([(float(x), 1.0) for x in caught])
            part["false_flag_rate"][name] = ratio_ci([(float(x), 1.0) for x in clean])
        leaky_ix = [i for i, lk in enumerate(leaky) if lk]
        steps = [("scanner + tagger identifiers", "regex only", "adding tagger-extracted identifiers to the scanner"),
                 ("full gate", "scanner + tagger identifiers", "adding the tagger on the draft itself"),
                 ("full gate", "tagger on draft only", "adding the scanner to the tagger")]
        for a, b, why in steps:
            if a in cfg and b in cfg:
                part["comparisons"][f"{a} vs {b}"] = {"question": why, "mcnemar_on_leaky_drafts":
                                                      mcnemar([cfg[a][i] for i in leaky_ix], [cfg[b][i] for i in leaky_ix])}
        out[system] = part
    return out


SECTIONS = {"pii": pii, "rewriter": rewriter, "classifier": classifier, "matching": matching, "gate": gate}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("sections", nargs="*", default=list(SECTIONS))
    a = ap.parse_args()
    path = RES / "significance.json"
    result = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    for name in a.sections:
        print(f"== {name}", flush=True)
        result[name] = SECTIONS[name]()
        path.write_text(json.dumps(result, indent=1), encoding="utf8")
    print(f"wrote {path}")


if __name__ == "__main__":
    sys.exit(main())
