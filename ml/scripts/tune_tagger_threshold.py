"""Tune the tagger's decision threshold for recall, the way the product needs it.

A token is tagged "O" (not an identifier) only if P(O) >= t. Plain argmax is roughly t = 0.5; a higher t
catches more identifiers at the cost of more highlights. The threshold is chosen on dev only, as the value
with the best privacy F2 (recall weighted 4x over character precision), then reported once on test,
adversarial, the held-out real Urdu news corpus, and the clean gold summaries (false hold rate).

    uv run python scripts/tune_tagger_threshold.py --model models/tagger-xlmr-base/final [--write]
-> results/tagger/threshold__<model>.json; --write saves <model>/decision.json, which the ML server reads.
"""

import argparse
import json
import os
import sys
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

from awaazbench.metrics import S, evaluate  # noqa: E402
from awaazbench.postprocess import clean  # noqa: E402
from awaazbench.tagger import Tagger, decode  # noqa: E402

DATA = ML / "data" / "awaazbench"
GRID = [None, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98]


def read(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.open(encoding="utf8")] if p.exists() else []


def to_s(spans: list[dict]) -> list[S]:
    return [S(s["start"], s["end"], s["label"]) for s in spans]


class Cached:
    """Logits computed once per set; decoding at each threshold is cheap."""

    def __init__(self, tagger: Tagger, texts: list[str], batch: int = 32):
        self.texts, self.parts = texts, []
        for i in range(0, len(texts), batch):
            self.parts.append(tagger.logits(texts[i:i + batch]))

    def spans(self, t: float | None) -> list[list[S]]:
        out = []
        for recs, ds, lg in self.parts:
            out += [clean(r["text"], ps) for r, ps in zip(recs, decode(recs, ds, lg, t))]
        return out


def scores(recs: list[dict], cache: Cached, t: float | None, labels: tuple[str, ...] | None = None) -> dict:
    preds = cache.spans(t)
    items = [(r["text"], [s for s in to_s(r["spans"]) if labels is None or s.label in labels],
              [p for p in ps if labels is None or p.label in labels]) for r, ps in zip(recs, preds)]
    o = evaluate(items, labels)
    return {"strict_f1": o["strict"]["f1"], "privacy_recall": o["privacy"]["recall"],
            "char_precision": o["privacy"]["char_precision"], "privacy_f2": o["privacy"]["f2"]}


def hold_rate(cache: Cached, t: float | None) -> float:
    preds = cache.spans(t)
    return round(sum(any(s.label != "DATE" for s in ps) for ps in preds) / len(preds), 4)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/tagger-xlmr-base/final")
    p.add_argument("--device", default=os.environ.get("DEVICE", "cpu"))
    p.add_argument("--write", action="store_true", help="save the chosen threshold next to the model")
    a = p.parse_args()
    tagger = Tagger(ML / a.model, device=a.device, postprocess=False, o_threshold=None)
    sets = {
        "dev": (read(DATA / "dev.jsonl") + read(DATA / "seeded_dev.jsonl"), None),
        "test": (read(DATA / "test.jsonl") + read(DATA / "seeded_test.jsonl"), None),
        "adversarial": (read(DATA / "adversarial.jsonl"), None),
        "urdu_news_real": ([r for r in read(DATA / "real" / "urdu_ner.jsonl") if r["meta"]["corpus"] == "jahangir"],
                           ("PERSON", "ORG")),
    }
    caches = {k: Cached(tagger, [r["text"] for r in recs]) for k, (recs, _) in sets.items()}
    summaries = [r["summary"] for r in sets["dev"][0] if r.get("summary")]
    test_summaries = [r["summary"] for r in sets["test"][0] if r.get("summary")]
    sum_dev, sum_test = Cached(tagger, summaries), Cached(tagger, test_summaries)

    dev_rows = []
    for t in GRID:
        row = {"o_threshold": t, **scores(sets["dev"][0], caches["dev"], t), "summary_hold_rate": hold_rate(sum_dev, t)}
        dev_rows.append(row)
        print("dev", row)
    chosen = max(dev_rows, key=lambda r: r["privacy_f2"])["o_threshold"]
    report = {}
    for t in (None, chosen):
        key = "argmax" if t is None else f"o_threshold={t}"
        report[key] = {name: scores(recs, caches[name], t, labels) for name, (recs, labels) in sets.items() if name != "dev"}
        report[key]["test_summary_hold_rate"] = hold_rate(sum_test, t)
        print(key, json.dumps(report[key]))
    out = {"model": a.model, "chosen_on_dev": chosen, "dev_curve": dev_rows, "reported_once": report}
    name = Path(a.model).parent.name
    (ML / "results" / "tagger" / f"threshold__{name}.json").write_text(json.dumps(out, indent=1), encoding="utf8")
    if a.write and chosen is not None:
        (ML / a.model / "decision.json").write_text(json.dumps({"o_threshold": chosen, "chosen_by": "dev privacy F2"}))
        print(f"wrote {a.model}/decision.json")


if __name__ == "__main__":
    main()
