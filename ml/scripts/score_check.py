"""Turn exported check answers into label-quality numbers for the dataset card.

    uv run python scripts/score_check.py path/to/answers.json
Writes ml/results/label_check.json.
"""

import json
import sys
from collections import Counter
from pathlib import Path

ML = Path(__file__).resolve().parents[1]


def main() -> None:
    answers = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))["answers"]
    sample = {r["id"]: r for r in json.loads((ML / "data" / "check" / "sample.json").read_text(encoding="utf8"))}
    checked = {k: v for k, v in answers.items() if k in sample and v.get("type_ok") and v.get("summary_safe")}
    spans = wrong = missed = 0
    wrong_by_label: Counter = Counter()
    total_by_label: Counter = Counter()
    yes = Counter()
    for rid, a in checked.items():
        rec = sample[rid]
        for s in rec["spans"]:
            total_by_label[s["label"]] += 1
            if s["start"] in a.get("wrong", []):
                wrong_by_label[s["label"]] += 1
        spans += len(rec["spans"])
        wrong += len(a.get("wrong", []))
        missed += len([m for m in a.get("missed", "").splitlines() if m.strip()])
        for q in ("type_ok", "urgency_ok", "summary_safe"):
            yes[q] += a.get(q) == "yes"
    n = max(1, len(checked))
    out = {
        "records_checked": len(checked),
        "span_precision": round(1 - wrong / max(1, spans), 4),  # share of marked spans the checker accepted
        # accepted spans / (accepted spans + identifiers the checker found missing)
        "span_recall_estimate": round((spans - wrong) / max(1, spans - wrong + missed), 4),
        "missed_per_record": round(missed / n, 3),
        "wrong_rate_by_label": {k: round(wrong_by_label[k] / v, 4) for k, v in sorted(total_by_label.items())},
        "type_correct": round(yes["type_ok"] / n, 4),
        "urgency_correct": round(yes["urgency_ok"] / n, 4),
        "summary_safe_and_faithful": round(yes["summary_safe"] / n, 4),
    }
    (ML / "results").mkdir(exist_ok=True)
    (ML / "results" / "label_check.json").write_text(json.dumps(out, indent=2), encoding="utf8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
