"""Span metrics for identifier detection.

Two views are reported, because they answer different questions:
- strict: a predicted span counts only if start, end and label all match a gold span
  (standard entity-level precision / recall / F1, per label and overall);
- privacy: label-agnostic. A gold identifier is "protected" if predicted spans (of any label)
  cover at least COVER of its non-space characters. Leak rate = 1 - protected share. Character
  precision is the share of predicted characters that fall inside some gold span.
F2 weights recall twice as much as precision, matching the cost asymmetry: a leaked name can
expose a survivor, an over-redacted word only makes the summary vaguer.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass

COVER = 0.8


@dataclass(frozen=True)
class S:
    start: int
    end: int
    label: str


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    f2 = 5 * p * r / (4 * p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4), "f2": round(f2, 4),
            "support": tp + fn}


def _chars(text: str, spans) -> set[int]:
    return {i for s in spans for i in range(s.start, s.end) if not text[i].isspace()}


def protected_flags(text: str, gold: list[S], pred: list[S]) -> list[bool]:
    """Per gold identifier: is it protected (>= COVER of its characters covered by any prediction)? The same rule as
    evaluate(), kept per identifier so paired significance tests can compare two systems on the same identifiers."""
    covered = _chars(text, pred)
    out = []
    for g in gold:
        need = _chars(text, [g])
        out.append(not need or len(need & covered) / len(need) >= COVER)
    return out


def evaluate(items: list[tuple[str, list[S], list[S]]], labels: tuple[str, ...] | None = None) -> dict:
    """items: (text, gold spans, predicted spans). Returns strict and privacy metrics."""
    tp, fp, fn = Counter(), Counter(), Counter()
    protected, total = Counter(), Counter()
    pred_chars = pred_chars_in_gold = 0
    docs_clean = docs = 0
    for text, gold, pred in items:
        gold_set, pred_set = set(gold), set(pred)
        for s in pred_set:
            (tp if s in gold_set else fp)[s.label] += 1
        for s in gold_set - pred_set:
            fn[s.label] += 1
        covered = _chars(text, pred)
        gold_chars = _chars(text, gold)
        pred_chars += len(covered)
        pred_chars_in_gold += len(covered & gold_chars)
        leaked = False
        for g in gold:
            need = _chars(text, [g])
            ok = not need or len(need & covered) / len(need) >= COVER
            protected[g.label] += ok
            total[g.label] += 1
            leaked |= not ok
        docs += 1
        docs_clean += not leaked
    labels = labels or tuple(sorted(set(tp) | set(fn) | set(fp)))
    per_label = {}
    for lab in labels:
        m = _prf(tp[lab], fp[lab], fn[lab])
        m["protected"] = round(protected[lab] / total[lab], 4) if total[lab] else None
        per_label[lab] = m
    strict = _prf(sum(tp.values()), sum(fp.values()), sum(fn.values()))
    privacy_recall = sum(protected.values()) / max(1, sum(total.values()))
    char_precision = pred_chars_in_gold / pred_chars if pred_chars else 0.0
    return {
        "strict": strict,
        "privacy": {
            "recall": round(privacy_recall, 4),
            "leak_rate": round(1 - privacy_recall, 4),
            "char_precision": round(char_precision, 4),
            "f2": round(5 * char_precision * privacy_recall / (4 * char_precision + privacy_recall), 4)
            if char_precision + privacy_recall else 0.0,
            "docs_fully_protected": round(docs_clean / max(1, docs), 4),
        },
        "per_label": per_label,
        "n_docs": docs,
        "n_gold": sum(total.values()),
    }


def by_group(items: list[tuple[str, list[S], list[S]]], groups: list[str]) -> dict:
    buckets: dict[str, list] = defaultdict(list)
    for it, g in zip(items, groups):
        buckets[g].append(it)
    return {g: evaluate(v) for g, v in sorted(buckets.items())}
