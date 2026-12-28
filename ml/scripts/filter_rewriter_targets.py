"""Screen the gold public summaries with the trained tagger before they train the rewriter.

Some generated summaries keep paraphrased quasi-identifiers ("the only woman in her department") that the
generator's own leak check misses. Training the rewriter on them would teach it to leak. This writes the ids
of training records whose summary the post-processed tagger does NOT flag (dates are allowed), and the
rewriter samples its training pairs only from those.

    uv run python scripts/filter_rewriter_targets.py --model models/tagger-xlmr-base/final
-> data/awaazbench/rewriter_clean_ids.json (+ the flag statistics)
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

from awaazbench.tagger import Tagger  # noqa: E402

DATA = ML / "data" / "awaazbench"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/tagger-xlmr-base/final")
    p.add_argument("--device", default="cpu")
    a = p.parse_args()
    tagger = Tagger(ML / a.model, device=a.device, postprocess=True)
    recs = [json.loads(line) for name in ("train.jsonl", "seeded_train.jsonl")
            for line in (DATA / name).open(encoding="utf8") if (DATA / name).exists()]
    recs = [r for r in recs if r.get("summary")]
    keep, labels = [], Counter()
    for i in range(0, len(recs), 64):
        batch = recs[i:i + 64]
        for r, spans in zip(batch, tagger([r["summary"] for r in batch])):
            flags = [s for s in spans if s["label"] != "DATE"]
            labels.update(s["label"] for s in flags)
            if not flags:
                keep.append(r["id"])
    out = {"model": a.model, "screened": len(recs), "kept": len(keep),
           "flagged_share": round(1 - len(keep) / len(recs), 4), "flag_labels": dict(labels.most_common()), "ids": keep}
    (DATA / "rewriter_clean_ids.json").write_text(json.dumps(out, indent=1), encoding="utf8")
    print({k: v for k, v in out.items() if k != "ids"})


if __name__ == "__main__":
    main()
