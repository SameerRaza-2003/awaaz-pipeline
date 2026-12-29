"""Choose the confidence threshold the backend uses before it fills harassment type from the classifier.

A wrong type routes a case to the wrong communities, so a low-confidence prediction should be left as
"other" (intake or the survivor decides). The threshold is chosen on REAL SafeCity dev stories only, as the
lowest confidence at which accepted predictions are at least --target accurate, then reported once on the
real test stories and on the synthetic test.

    uv run python scripts/calibrate_classifier.py --model models/classifier-cls-xlmr-base
-> results/classifier/calibration.json
"""

import argparse
import json
import sys
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

from awaazbench.classifier import Classifier  # noqa: E402

DATA = ML / "data" / "awaazbench"


def read(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.open(encoding="utf8")] if p.exists() else []


def predict(clf: Classifier, recs: list[dict]) -> list[tuple[float, bool]]:
    out = []
    for i in range(0, len(recs), 32):
        batch = recs[i:i + 32]
        for r, p in zip(batch, clf([r["text"] for r in batch])):
            out.append((p["harassment_type_confidence"], p["harassment_type"] == r["harassment_type"]))
    return out


def at(preds: list[tuple[float, bool]], t: float) -> dict:
    kept = [ok for c, ok in preds if c >= t]
    return {"threshold": t, "coverage": round(len(kept) / len(preds), 4),
            "accuracy_when_filled": round(sum(kept) / len(kept), 4) if kept else None, "n": len(preds)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/classifier-cls-xlmr-base")
    p.add_argument("--target", type=float, default=0.90, help="required accuracy of filled-in types on real dev")
    p.add_argument("--device", default="cpu")
    a = p.parse_args()
    clf = Classifier(ML / a.model, device=a.device)
    real = [r for r in read(DATA / "real" / "safecity.jsonl") if r.get("harassment_type")]
    sets = {"real_dev": [r for r in real if r["split"] == "dev"], "real_test": [r for r in real if r["split"] == "test"],
            "synthetic_test": read(DATA / "test.jsonl")}
    preds = {k: predict(clf, v) for k, v in sets.items()}
    grid = [round(0.30 + 0.05 * i, 2) for i in range(14)]
    curve = {k: [at(v, t) for t in grid] for k, v in preds.items()}
    ok = [row["threshold"] for row in curve["real_dev"]
          if row["accuracy_when_filled"] is not None and row["accuracy_when_filled"] >= a.target]
    chosen = min(ok) if ok else grid[-1]
    out = {"model": a.model, "target_accuracy": a.target, "chosen_threshold": chosen,
           "at_chosen": {k: at(v, chosen) for k, v in preds.items()}, "curve": curve}
    path = ML / "results" / "classifier" / "calibration.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf8")
    print(json.dumps({k: out[k] for k in ("chosen_threshold", "at_chosen")}, indent=1))
    for row in curve["real_dev"]:
        print(row)


if __name__ == "__main__":
    main()
