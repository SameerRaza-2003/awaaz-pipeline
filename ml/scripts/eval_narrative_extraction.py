"""End-to-end check of the scanner gate fed by tagger-extracted identifiers.

Production (PII_BACKEND=tagger): identifiers the tagger finds in the survivor's narrative become "known
entities" for backend/app/tools/pii.py, which then scans the public summary for them. This replays that on the
real outputs of the hosted rewriters (results/rewriter/outputs/), whose true leaks are known from the gold spans
(validate.leaks), and reports for each extraction threshold:
  catch rate       share of leaking summaries the scanner flags
  false flag rate  share of clean summaries it flags (each one sends the draft back for a rewrite)
Reference rows: regex only (no known entities) and the gold identifiers (the best any extractor could do).

    uv run python scripts/eval_narrative_extraction.py --model models/tagger-xlmr-base/final
-> results/tagger/narrative_extraction__<model>.json
"""

import argparse
import json
import os
import sys
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

from awaazbench import validate  # noqa: E402
from awaazbench.baselines import KIND_OF, PII  # noqa: E402
from awaazbench.postprocess import clean  # noqa: E402
from awaazbench.schema import Span  # noqa: E402
from awaazbench.tagger import Tagger, decode  # noqa: E402

DATA = ML / "data" / "awaazbench"
# same mapping as backend/app/ml_client.py KIND (dates and quasi-identifiers are not scanner entities)
KIND = {"PERSON": "person", "ORG": "org", "LOCATION": "place", "ADDRESS": "contact", "PHONE": "contact",
        "EMAIL": "contact", "CNIC": "identifier", "HANDLE": "identifier", "VEHICLE": "identifier",
        "ID_NUMBER": "identifier"}


def read(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.open(encoding="utf8")] if p.exists() else []


def known_from(text: str, spans) -> list[dict]:
    seen, out = set(), []
    for s in spans:
        kind, value = KIND.get(s.label), text[s.start:s.end].strip()
        if kind and len(value) >= 2 and (value, kind) not in seen:
            seen.add((value, kind))
            out.append({"value": value, "kind": kind})
    return out


def rates(flags: list[bool], leaky: list[bool]) -> dict:
    caught = sum(f for f, lk in zip(flags, leaky) if lk)
    false = sum(f for f, lk in zip(flags, leaky) if not lk)
    n_leak, n_clean = sum(leaky), len(leaky) - sum(leaky)
    return {"catch_rate": round(caught / max(1, n_leak), 4), "false_flag_rate": round(false / max(1, n_clean), 4),
            "leaky": n_leak, "clean": n_clean}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/tagger-xlmr-base/final")
    p.add_argument("--device", default=os.environ.get("DEVICE", "cpu"))
    p.add_argument("--systems", nargs="+", default=["hosted-deepseek-v4-flash", "hosted-gpt-4.1-mini"])
    a = p.parse_args()
    recs = {r["id"]: r for r in read(DATA / "test.jsonl") + read(DATA / "seeded_test.jsonl")}
    tagger = Tagger(ML / a.model, device=a.device, postprocess=False, o_threshold=None)
    tagger_pp = Tagger(ML / a.model, device=a.device, postprocess=True, o_threshold=None)
    ids = sorted(recs)
    texts = [recs[i]["text"] for i in ids]
    parts = [tagger.logits(texts[k:k + 32]) for k in range(0, len(texts), 32)]

    def extracted(t):
        out = []
        for rs, ds, lg in parts:
            out += [known_from(r["text"], clean(r["text"], ps)) for r, ps in zip(rs, decode(rs, ds, lg, t))]
        return dict(zip(ids, out))

    known = {"regex only": {i: [] for i in ids},
             "gold identifiers (oracle)": {i: [{"value": s["text"], "kind": KIND_OF[s["label"]]}
                                               for s in recs[i]["spans"] if s["label"] in KIND_OF] for i in ids}}
    for t in (None, 0.7, 0.8, 0.9):
        known["tagger " + ("argmax" if t is None else f"o_threshold={t}")] = extracted(t)
    result = {"model": a.model, "systems": {}}
    flag_data: dict = {}
    for system in a.systems:
        outs = [o for o in read(ML / "results" / "rewriter" / "outputs" / f"{system}__test.jsonl") if o["id"] in recs]
        leaky = [bool(validate.leaks(o["output"], [Span(**s) for s in recs[o["id"]]["spans"]],
                                     [tuple(e) for e in recs[o["id"]]["meta"].get("given_entities", [])])) for o in outs]
        rows = {}
        scans = {}
        for name, kn in known.items():
            flags = [bool(PII.scan(o["output"], kn[o["id"]]).findings) for o in outs]
            scans[name] = flags
            rows[name] = rates(flags, leaky)
            print(f"{system:26s} {name:28s} {rows[name]}")
        # the full production gate also runs the tagger on the summary itself (privacy.full_check)
        summ = []
        for k in range(0, len(outs), 32):
            summ += [any(sp["label"] != "DATE" for sp in doc) for doc in tagger_pp([o["output"] for o in outs[k:k + 32]])]
        rows["tagger on summary only"] = rates(summ, leaky)
        rows["full gate: scanner(tagger argmax) + tagger on summary"] = rates(
            [a or b for a, b in zip(scans["tagger argmax"], summ)], leaky)
        for name in ("tagger on summary only", "full gate: scanner(tagger argmax) + tagger on summary"):
            print(f"{system:26s} {name:28s} {rows[name]}")
        result["systems"][system] = rows
        flag_data[system] = {"leaky": leaky, "flags": {  # per draft, for awaazbench.significance (no text stored)
            "regex only": scans["regex only"], "scanner + tagger identifiers": scans["tagger argmax"],
            "tagger on draft only": summ, "full gate": [x or y for x, y in zip(scans["tagger argmax"], summ)]}}
    out = ML / "results" / "tagger" / f"narrative_extraction__{Path(a.model).parent.name}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf8")
    (ML / "results" / "tagger" / "narrative_extraction_flags.json").write_text(json.dumps(flag_data), encoding="utf8")


if __name__ == "__main__":
    main()
