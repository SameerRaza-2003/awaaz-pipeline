"""Ablation: the saved tagger with raw decoding vs. with awaazbench.postprocess.clean.

    uv run python scripts/eval_postprocess.py --model models/tagger-xlmr-base/final
Scores test and adversarial (same metrics as the tagger runs) and the share of clean gold public
summaries the tagger would hold back ("false hold rate": every flag on a clean summary puts it on hold).
Writes results/tagger/postprocess__<model>.json.
"""

import argparse
import json
import os
import sys
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

from awaazbench.metrics import S, by_group, evaluate  # noqa: E402
from awaazbench.postprocess import clean  # noqa: E402
from awaazbench.tagger import Tagger  # noqa: E402

DATA = ML / "data" / "awaazbench"


def read(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.open(encoding="utf8")] if p.exists() else []


def to_s(spans: list[dict]) -> list[S]:
    return [S(s["start"], s["end"], s["label"]) for s in spans]


def run(tagger: Tagger, texts: list[str], batch: int = 32) -> list[list[S]]:
    out: list[list[S]] = []
    for i in range(0, len(texts), batch):
        out += [to_s(d) for d in tagger(texts[i:i + batch])]
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/tagger-xlmr-base/final")
    p.add_argument("--device", default=os.environ.get("DEVICE", "cpu"))
    a = p.parse_args()
    tagger = Tagger(ML / a.model, device=a.device, postprocess=False)  # raw; clean() is applied below
    result: dict = {"model": a.model}
    for name, recs in (("test", read(DATA / "test.jsonl") + read(DATA / "seeded_test.jsonl")),
                       ("adversarial", read(DATA / "adversarial.jsonl"))):
        raw = run(tagger, [r["text"] for r in recs])
        post = [clean(r["text"], ps) for r, ps in zip(recs, raw)]
        for kind, preds in (("raw", raw), ("postprocessed", post)):
            items = [(r["text"], to_s(r["spans"]), ps) for r, ps in zip(recs, preds)]
            result.setdefault(name, {})[kind] = {"overall": evaluate(items),
                                                 "by_lang": by_group(items, [r["lang"] for r in recs])}
        # false holds on clean gold summaries (dates are allowed in public text)
        sums = [r["summary"] for r in recs if r.get("summary")]
        sraw = run(tagger, sums)
        spost = [clean(t, ps) for t, ps in zip(sums, sraw)]
        result[name]["summary_hold_rate"] = {
            k: round(sum(1 for ps in v if any(s.label != "DATE" for s in ps)) / len(sums), 4)
            for k, v in (("raw", sraw), ("postprocessed", spost))}
        result[name]["summary_flags_postprocessed"] = [
            [f"{s.label}:{t[s.start:s.end]}" for s in ps if s.label != "DATE"] for t, ps in zip(sums, spost)
            if any(s.label != "DATE" for s in ps)][:40]
        for kind in ("raw", "postprocessed"):
            o = result[name][kind]["overall"]
            print(f"{name:12s} {kind:14s} strict F1 {o['strict']['f1']:.3f} privacy recall {o['privacy']['recall']:.3f} "
                  f"char-P {o['privacy']['char_precision']:.3f} | clean-summary hold rate {result[name]['summary_hold_rate'][kind]:.3f}")
    out = ML / "results" / "tagger" / f"postprocess__{Path(a.model).parent.name}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    main()
