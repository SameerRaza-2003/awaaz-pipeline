"""Build ml/results/REPORT.md (tables) and ml/results/figures/*.png from the result JSON files.

    uv run python -m awaazbench.report
"""

import json
import re
import statistics
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
RES = ML / "results"
FIG = RES / "figures"


def load(sub: str) -> dict[str, dict]:
    d = RES / sub
    return {p.stem: json.loads(p.read_text(encoding="utf8")) for p in sorted(d.glob("*.json"))} if d.exists() else {}


def f(x, nd: int = 3) -> str:
    return "–" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(f(c) if not isinstance(c, str) else c for c in r) + " |" for r in rows]
    return "\n".join(out)


def mean_sd(vals: list[float]) -> str:
    vals = [v for v in vals if v is not None]
    if not vals:
        return "–"
    if len(vals) == 1:
        return f"{vals[0]:.3f}"
    return f"{statistics.mean(vals):.3f} ± {statistics.stdev(vals):.3f}"


# ---------------------------------------------------------------- identifier detection

def pii_section() -> str:
    base = load("baselines")
    tag = {k: v for k, v in load("tagger").items() if "run" in v}  # training runs only, not the analysis files
    lines = ["## 1. Identifier detection (tagger vs. baselines)", ""]
    rows = []
    for name, r in base.items():
        if r["split"] != "test":
            continue
        o = r["overall"]
        rows.append([f"baseline: {r['method']}", o["strict"]["f1"], o["privacy"]["recall"], o["privacy"]["leak_rate"],
                     o["privacy"]["char_precision"], o["privacy"]["f2"], o["privacy"]["docs_fully_protected"],
                     r.get("ms_per_doc"), r.get("cost_usd")])
    for name, r in tag.items():
        t = r["test"].get("test")
        if not t:
            continue
        o = t["overall"]
        rows.append([f"tagger: {name}", o["strict"]["f1"], o["privacy"]["recall"], o["privacy"]["leak_rate"],
                     o["privacy"]["char_precision"], o["privacy"]["f2"], o["privacy"]["docs_fully_protected"],
                     t.get("ms_per_doc_gpu"), 0.0])
    lines += ["Test split (synthetic test + SafeCity-seeded test; never used for tuning).", "",
              table(["system", "strict F1", "privacy recall", "leak rate", "char precision", "privacy F2",
                     "docs fully protected", "ms/doc", "cost $"], rows), ""]

    seeds = [r for n, r in tag.items() if re.fullmatch(r"xlmr-base(-seed\d)?", n) and r["test"].get("test")]
    if seeds:
        lines += [f"Reliability, xlmr-base over {len(seeds)} seeds: strict F1 "
                  f"{mean_sd([r['test']['test']['overall']['strict']['f1'] for r in seeds])}, privacy recall "
                  f"{mean_sd([r['test']['test']['overall']['privacy']['recall'] for r in seeds])}.", ""]

    # per-language privacy recall
    rows = []
    for name, r in list(base.items()) + list(tag.items()):
        by = r.get("by_lang") or (r.get("test", {}).get("test") or {}).get("by_lang")
        if not by or (name in base and base[name]["split"] != "test"):
            continue
        label = f"baseline: {r['method']}" if name in base else f"tagger: {name}"
        rows.append([label] + [by.get(lang, {}).get("privacy", {}).get("recall") for lang in ("en", "roman_ur", "ur", "mixed")])
    lines += ["### Privacy recall by language", "", table(["system", "en", "roman_ur", "ur", "mixed"], rows), ""]

    main = tag.get("xlmr-base")
    if main and main["test"].get("test"):
        pl = main["test"]["test"]["overall"]["per_label"]
        lines += ["### Per label (xlmr-base, test)", "",
                  table(["label", "precision", "recall", "F1", "protected", "support"],
                        [[k, v["precision"], v["recall"], v["f1"], v["protected"], v["support"]] for k, v in pl.items()]), ""]

    rows = []
    for name, r in list(base.items()):
        if r["split"] == "adversarial":
            rows.append([f"baseline: {r['method']}", r["overall"]["privacy"]["recall"], r["overall"]["strict"]["f1"]])
    for name, r in tag.items():
        a = r["test"].get("adversarial")
        if a:
            rows.append([f"tagger: {name}", a["overall"]["privacy"]["recall"], a["overall"]["strict"]["f1"]])
    if rows:
        lines += ["### Adversarial split (prompt injection, obfuscated numbers, names that are common words, Urdu digits, vague reports)",
                  "", table(["system", "privacy recall", "strict F1"], rows), ""]

    rows = [[n, r["test"]["urdu_news_real"]["overall"]["strict"]["f1"], r["test"]["urdu_news_real"]["overall"]["privacy"]["recall"]]
            for n, r in tag.items() if r["test"].get("urdu_news_real")]
    if rows:
        lines += ["### Real Urdu news text (Jahangir corpus, held out; PERSON and ORG only)", "",
                  table(["tagger run", "strict F1", "privacy recall"], rows), ""]
    lines.append(learning_curve(tag))
    return "\n".join(lines)


def learning_curve(tag: dict) -> str:
    pts = sorted((r["n_train_bench"], r["test"]["test"]["overall"]) for n, r in tag.items()
                 if (n.startswith("lc-") or n == "xlmr-base") and r["test"].get("test"))
    if len(pts) < 2:
        return ""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    xs = [p[0] for p in pts]
    fig, ax = plt.subplots(figsize=(6, 3.6))
    ax.plot(xs, [p[1]["privacy"]["recall"] for p in pts], marker="o", label="privacy recall")
    ax.plot(xs, [p[1]["strict"]["f1"] for p in pts], marker="s", label="strict F1")
    ax.set_xscale("log")
    ax.set_xlabel("AwaazBench training records (log scale)")
    ax.set_ylim(0, 1)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / "tagger_learning_curve.png", dpi=160)
    plt.close(fig)
    return ("### Learning curve\n\n![learning curve](figures/tagger_learning_curve.png)\n\n" +
            table(["training records", "strict F1", "privacy recall"], [[x, p["strict"]["f1"], p["privacy"]["recall"]] for x, p in pts]) + "\n")


# ---------------------------------------------------------------- classifier

def classifier_section() -> str:
    res = load("classifier")
    if not res:
        return ""
    rows = []
    for name, r in res.items():
        t = r.get("test", {})

        def g(split, task, key):
            return (t.get(split, {}).get(task) or {}).get(key)

        imm = (t.get("test_synthetic", {}).get("urgency") or {}).get("per_class_recall", {}).get("immediate")
        ms = g("test_synthetic", "type", "ms_per_doc_gpu") or g("test_synthetic", "type", "ms_per_doc_cpu")
        rows.append([name, g("test_synthetic", "type", "accuracy"), g("test_synthetic", "type", "macro_f1"),
                     g("test_safecity_real", "type", "accuracy"), g("test_safecity_real", "type", "macro_f1"),
                     g("test_synthetic", "urgency", "macro_f1"), imm, g("adversarial", "type", "macro_f1"),
                     ms, r.get("ms_per_doc_cpu")])
    return "\n".join(["## 2. Report classifier", "",
                      table(["run", "type acc (synthetic)", "type macro-F1 (synthetic)", "type acc (SafeCity real)",
                             "type macro-F1 (SafeCity real)", "urgency macro-F1", "recall of 'immediate'",
                             "type macro-F1 (adversarial)", "ms/doc", "ms/doc CPU"], rows), ""])


# ---------------------------------------------------------------- matching / duplicates

def matching_section() -> str:
    res = load("matching")
    lines = []
    rows, held = [], []
    for name, r in res.items():
        if not name.startswith("match_"):
            continue
        if name.startswith("match_holdout"):
            for method, m in r.items():
                sel = m["selection_tuned_on_dev"]
                held.append([method, m["ranking"]["ndcg@5"], m["ranking"]["mrr"], m["ranking"]["recall@5"],
                             m["ranking"]["p@1"], sel["precision"], sel["recall"], sel["f1"]])
            continue
        for method, m in r.items():
            sel = m["selection_tuned_on_dev"]
            rows.append([method, m["ranking"]["ndcg@5"], m["ranking"]["mrr"], m["ranking"]["recall@5"], m["ranking"]["p@1"],
                         sel["precision"], sel["recall"], sel["f1"], m["ms_per_query"]])
            if "selection_production_threshold_0.50" in m:
                p = m["selection_production_threshold_0.50"]
                rows.append([f"{method} (production threshold 0.50)", None, None, None, None, p["precision"], p["recall"], p["f1"], None])
    if rows:
        lines += ["## 3. Community matching", "", "Selection threshold tuned on dev, applied to test.", "",
                  table(["method", "nDCG@5", "MRR", "Recall@5", "P@1", "sel. precision", "sel. recall", "sel. F1", "ms/query"], rows), ""]
    if held:
        lines += ["### Unseen communities (`--holdout`)", "",
                  "Fine-tuned models are trained without 10 of the 40 communities and every method is scored on those "
                  "10 only. The candidate set is 10 instead of 40, so absolute numbers are higher than above; compare "
                  "rows within this table.", "",
                  table(["method", "nDCG@5", "MRR", "Recall@5", "P@1", "sel. precision", "sel. recall", "sel. F1"], held), ""]
    rows = []
    for name, r in res.items():
        if not name.startswith("dupes_"):
            continue
        for method, m in r.items():
            prod = m.get("at_production_threshold") or {}
            rows.append([method, m["roc_auc"], m["pr_auc"], m["f1"], m["recall_same"], m["false_link_rate_near_miss"],
                         m["false_link_rate_same_type_city"], prod.get("f1"), prod.get("false_link_rate_near_miss")])
    if rows:
        lines += ["## 4. Duplicate-report detection", "",
                  table(["method", "ROC-AUC", "PR-AUC", "F1 (dev threshold)", "recall of true duplicates",
                         "false links: near misses", "false links: same type+city", "F1 at production threshold",
                         "near-miss false links at production threshold"], rows), ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- rewriter

def invented_city_rate(run: str) -> float | None:
    """Share of test outputs naming a city the report gives no basis for (validate.ungrounded_cities)."""
    from .validate import ungrounded_cities
    out = RES / "rewriter" / "outputs" / f"{run}__test.jsonl"
    if not out.exists():
        return None
    text = {}
    for name in ("test.jsonl", "seeded_test.jsonl"):
        p = ML / "data" / "awaazbench" / name
        if p.exists():
            text.update({r["id"]: r["text"] for r in map(json.loads, p.open(encoding="utf8"))})
    rows = [json.loads(line) for line in out.open(encoding="utf8")]
    rows = [r for r in rows if r["id"] in text]
    return round(sum(bool(ungrounded_cities(text[r["id"]], r["output"])) for r in rows) / len(rows), 3) if rows else None


def rewriter_section() -> str:
    res = load("rewriter")
    judge = res.pop("judge", None)
    if not res:
        return ""
    rows, lang_rows, label_rows = [], [], []
    for name, r in res.items():
        t = r.get("sets", {}).get("test")
        if not t:
            continue
        a = r["sets"].get("adversarial", {})
        rows.append([r["system"], t["identifier_leak_rate"], t["docs_with_leak"], a.get("docs_with_leak"),
                     invented_city_rate(name), t["rougeL"], t["bertscore_f1"], t["empty_rate"], t["seconds_per_doc"],
                     t["cost_usd"]])
        lang_rows.append([r["system"]] + [t["by_lang"].get(lang, {}).get("identifier_leak_rate") for lang in ("en", "roman_ur", "ur", "mixed")])
        label_rows.append([r["system"]] + [t["per_label_leak_rate"].get(lab) for lab in ("PERSON", "ORG", "LOCATION", "PHONE", "QUASI_ID", "DATE")])
    judge_lines = []
    if judge:
        jrows = [[n, s["n"], s["failed"], s["mean_faithfulness"], s["summaries_with_unsupported_facts"],
                  s["summaries_missing_key_facts"], s["summaries_with_identifying_details"]]
                 for n, s in judge["systems"].items()]
        judge_lines = [f"### External judge ({judge['judge']}, same {judge['sample_size']} test reports per system)", "",
                       table(["system", "judged", "judge failures", "mean faithfulness (1-5)", "unsupported facts",
                              "missing key facts", "identifying details"], jrows), ""]
    examples = []
    for name, r in res.items():
        for ex in r.get("sets", {}).get("test", {}).get("examples", [])[:2]:
            examples.append(f"- **{r['system']}**, `{ex['id']}`: leaked {ex['leaked']}. Output: \"{ex['output'][:220]}…\"")
    return "\n".join([
        "## 5. Anonymising rewriter (report -> English public summary)", "",
        table(["system", "identifier leak rate", "docs with any leak", "adversarial docs with leak",
               "invented city", "ROUGE-L", "BERTScore F1", "empty outputs", "s/doc", "cost $"], rows), "",
        "Invented city: the output names a city the report gives no basis for (no spelling of it, and none of its "
        "areas or landmarks, appears in the report). ROUGE-L and BERTScore compare against gold summaries that "
        "themselves name an ungrounded city about 65% of the time, so they favour systems trained to imitate them.", "",
        "### Identifier leak rate by input language", "", table(["system", "en", "roman_ur", "ur", "mixed"], lang_rows), "",
        "### Leak rate by identifier type", "", table(["system", "PERSON", "ORG", "LOCATION", "PHONE", "QUASI_ID", "DATE"], label_rows), "",
        *judge_lines,
        "### Failure examples", "", *examples, ""])


def dataset_section() -> str:
    p = ML / "data" / "awaazbench" / "stats.json"
    if not p.exists():
        return ""
    s = json.loads(p.read_text())
    rows = [[k, v["records"], v["spans"], v["records_without_spans"], v["mean_words"],
             ", ".join(f"{a} {b}" for a, b in sorted(v["lang"].items()))] for k, v in s["splits"].items()]
    gen = [[m, g["accepted"], g["rejected_attempts"], g["acceptance_per_attempt"]] for m, g in s["generation"].items()]
    return "\n".join(["## 0. Dataset", "", table(["split", "records", "spans", "no spans", "mean words", "languages"], rows), "",
                      "Near-duplicates removed from eval splits (cosine >= 0.90 to any training record): " +
                      ", ".join(f"{k} {v['removed']}" for k, v in s["near_duplicates_removed"].items()), "",
                      table(["generator", "accepted", "rejected attempts", "acceptance per attempt"], gen), ""])


def _ci(x: dict) -> str:
    return f"{x['value']:.3f} [{x['ci95'][0]:.3f}, {x['ci95'][1]:.3f}]"


def _p(p: float) -> str:
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def significance_section() -> str:
    p = RES / "significance.json"
    if not p.exists():
        return ""
    d = json.loads(p.read_text(encoding="utf8"))
    lines = ["## 6. Confidence intervals and significance", "",
             "95% intervals from a bootstrap that resamples whole documents; paired comparisons use an exact McNemar test "
             "on the same items (identifiers, documents or queries) and a paired bootstrap for differences. "
             "Built by `python -m awaazbench.significance`.", ""]
    if "pii" in d:
        for split, part in d["pii"].items():
            rows = [[k, _ci(part["privacy_recall"][k]), _ci(part["strict_f1"][k]) if "strict_f1" in part else "–"] for k in part["privacy_recall"]]
            lines += [f"### Identifier detection, {split}", "", table(["system", "privacy recall [95% CI]", "strict F1 [95% CI]"], rows), ""]
            comp = [[k, v["question"], f"{v['recall_diff']['diff']:+.3f} [{v['recall_diff']['ci95'][0]:+.3f}, {v['recall_diff']['ci95'][1]:+.3f}]",
                     _p(v["mcnemar_identifiers"]["p_exact"]),
                     f"{v['strict_f1_diff']['diff']:+.3f} (p {_p(v['strict_f1_diff']['p_bootstrap'])})" if "strict_f1_diff" in v else "–"]
                    for k, v in part["comparisons"].items()]
            lines += [table(["comparison", "question", "recall difference [95% CI]", "McNemar p", "strict F1 difference"], comp), ""]
    if "classifier" in d:
        rows = [[k, _ci(v["accuracy"]["xlmr"]), _ci(v["accuracy"]["tfidf"]), f"{v['macro_f1']['xlmr']:.3f} vs {v['macro_f1']['tfidf']:.3f}",
                 f"[{v['macro_f1']['diff_ci95'][0]:+.3f}, {v['macro_f1']['diff_ci95'][1]:+.3f}]", _p(v["mcnemar_correct"]["p_exact"])]
                for k, v in d["classifier"].items()]
        lines += ["### Report classifier (harassment type): XLM-R vs TF-IDF", "",
                  table(["test set", "XLM-R accuracy", "TF-IDF accuracy", "macro-F1", "difference CI", "McNemar p"], rows), ""]
    if "matching" in d:
        m = d["matching"]
        rows = [[k, _ci(m["ndcg@5"][k]), _ci(m["p@1"][k])] for k in m["ndcg@5"]]
        comp = [[k, v["question"], f"{v['ndcg@5']['diff']:+.3f} [{v['ndcg@5']['ci95'][0]:+.3f}, {v['ndcg@5']['ci95'][1]:+.3f}]",
                 _p(v["ndcg@5"]["p_bootstrap"]), _p(v["mcnemar_p@1"]["p_exact"])] for k, v in m["comparisons"].items()]
        lines += [f"### Community matching ({m['n_queries']} test queries)", "", table(["method", "nDCG@5", "P@1"], rows), "",
                  table(["comparison", "question", "nDCG@5 difference", "p", "McNemar p (P@1)"], comp), ""]
    if "rewriter" in d:
        r = d["rewriter"]
        rows = [[k, _ci(r["identifier_leak_rate"][k]), _ci(r["docs_with_leak"][k]), _ci(r["invented_city"][k])] for k in r["identifier_leak_rate"]]
        comp = [[k, v["question"], f"{v['rate_a']:.3f} vs {v['rate_b']:.3f}", _p(v["mcnemar_docs"]["p_exact"])] for k, v in r["comparisons"].items()]
        lines += [f"### Public-summary drafting ({r['n_docs']} test reports)", "",
                  table(["system", "identifier leak rate", "summaries with a leak", "invented city"], rows), "",
                  table(["comparison", "question", "rates", "McNemar p"], comp), ""]
        if r.get("judge_faithfulness"):
            rows = [[k, f"{v['mean_a']:.2f} vs {v['mean_b']:.2f}", f"{v['diff']:+.2f} [{v['ci95'][0]:+.2f}, {v['ci95'][1]:+.2f}]", _p(v["p_bootstrap"]), v["n"]]
                    for k, v in r["judge_faithfulness"].items()]
            lines += [table(["judge faithfulness (1-5)", "means", "difference [95% CI]", "p", "reports"], rows), ""]
    if "gate" in d:
        for system, g in d["gate"].items():
            rows = [[k, _ci(g["catch_rate"][k]), f"{g['false_flag_rate'][k]['value']:.3f}"] for k in g["catch_rate"]]
            comp = [[k, v["question"], v["mcnemar_on_leaky_drafts"]["a_only"], v["mcnemar_on_leaky_drafts"]["b_only"],
                     _p(v["mcnemar_on_leaky_drafts"]["p_exact"])] for k, v in g["comparisons"].items()]
            lines += [f"### Privacy gate components, drafts by {system} ({g['n_leaky']} leaking of {g['n_drafts']})", "",
                      table(["gate", "leaking drafts caught [95% CI]", "clean drafts flagged"], rows), "",
                      table(["comparison", "question", "caught only by first", "caught only by second", "McNemar p"], comp), ""]
    return "\n".join(lines)


def main() -> None:
    parts = ["# AwaazBench results", "", "Generated by `python -m awaazbench.report` from `ml/results/*/*.json`.", "",
             dataset_section(), pii_section(), classifier_section(), matching_section(), rewriter_section(),
             significance_section()]
    (RES / "REPORT.md").write_text("\n".join(p for p in parts if p), encoding="utf8")
    print(f"wrote {RES / 'REPORT.md'}")


if __name__ == "__main__":
    main()
