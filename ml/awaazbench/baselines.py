"""Baselines for identifier detection on AwaazBench, scored with awaazbench.metrics.

    uv run python -m awaazbench.baselines --split test --methods regex regex_known llm:deepseek/deepseek-v4-flash

Methods
- regex: the production scanner (backend/app/tools/pii.py) with no extra knowledge.
- regex_known: the same scanner given every gold PERSON/ORG/LOCATION/contact value as a "known
  entity". This is the best case for today's pipeline, where intake slots supply the names to redact.
- llm:<model>: zero-shot extraction with a hosted LLM; returned strings are mapped back to every
  occurrence in the text.
"""

import argparse
import asyncio
import importlib.util
import json
import re
import time
from pathlib import Path

from .llm import Client, LLMError
from .metrics import S, by_group, evaluate
from .schema import SPAN_LABELS

ML = Path(__file__).resolve().parents[1]
DATA = ML / "data" / "awaazbench"
RESULTS = ML / "results" / "baselines"
PII_PATH = ML.parent / "backend" / "app" / "tools" / "pii.py"


def load_pii():
    spec = importlib.util.spec_from_file_location("awaaz_pii", PII_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PII = load_pii()
REGEX_LABEL = {"email": "EMAIL", "url": "HANDLE", "cnic": "CNIC", "phone": "PHONE", "handle": "HANDLE",
               "id_number": "ID_NUMBER", "street_address": "ADDRESS"}
KIND_OF = {"PERSON": "person", "ORG": "org", "LOCATION": "place", "ADDRESS": "contact", "PHONE": "contact",
           "EMAIL": "contact", "HANDLE": "identifier", "VEHICLE": "identifier", "ID_NUMBER": "identifier",
           "CNIC": "identifier"}


def load(split: str, files: list[str] | None) -> list[dict]:
    paths = [Path(f) for f in files] if files else [DATA / f"{split}.jsonl", DATA / f"seeded_{split}.jsonl"]
    recs = []
    for p in paths:
        if p.exists():
            recs += [json.loads(line) for line in p.open(encoding="utf8")]
    if not recs:
        raise SystemExit(f"no records for {split}")
    return recs


def gold(rec: dict) -> list[S]:
    return [S(s["start"], s["end"], s["label"]) for s in rec["spans"]]


def _find_all(text: str, needle: str) -> list[tuple[int, int]]:
    if not needle.strip():
        return []
    return [(m.start(), m.end()) for m in re.finditer(re.escape(needle.strip()), text)]


def regex_spans(text: str, known: list | None = None, kinds: dict | None = None) -> list[S]:
    res = PII.scan(text, known)
    out: list[S] = []
    for f in res.findings:
        if f["type"] == "known_entity":
            label = {"person": "PERSON", "org": "ORG", "place": "LOCATION"}.get(f.get("entity_kind"))
            if "start" in f:
                out.append(S(f["start"], f["end"], label or kinds.get(f["match"], "PERSON")))
            else:  # whole-value matches carry no offsets: locate the value
                for value, lab in (kinds or {}).items():
                    if f["match"] in (value, "contact digits"):
                        out += [S(a, b, lab) for a, b in _find_all(text, value)]
        else:
            out.append(S(f["start"], f["end"], REGEX_LABEL.get(f["type"], "ID_NUMBER")))
    return sorted(set(out), key=lambda s: (s.start, s.end))


def regex_known_spans(rec: dict) -> list[S]:
    known, kinds = [], {}
    for s in rec["spans"]:
        if s["label"] in KIND_OF:
            known.append({"value": s["text"], "kind": KIND_OF[s["label"]]})
            kinds[s["text"]] = s["label"]
    return regex_spans(rec["text"], known, kinds)


LLM_SYSTEM = """You find identifying details in harassment reports written in English, Roman Urdu or Urdu so
they can be removed before publication. Return JSON {"entities": [{"text": "...", "label": "..."}]} listing
every identifying detail exactly as written in the report (copy the characters exactly). Labels:
PERSON (named person), ORG (named company, school, university, hospital, shop), LOCATION (named area,
sector, market, mall, landmark, station below city level), ADDRESS, PHONE, CNIC, EMAIL, HANDLE (social
media username), VEHICLE (number plate), ID_NUMBER (employee id, roll number, FIR or account number),
DATE (specific calendar date), QUASI_ID (indirect identifier such as "the only female engineer on the
third floor"). Do not list city, province or country names, generic roles or relative times."""


async def llm_spans(client: Client, model: str, rec: dict) -> list[S]:
    try:
        out = await client.json(model, LLM_SYSTEM, rec["text"], temperature=0.0, max_tokens=1500)
    except LLMError:
        return []
    spans: list[S] = []
    for e in out.get("entities", []) or []:
        if not isinstance(e, dict):
            continue
        label = str(e.get("label", "")).upper()
        if label not in SPAN_LABELS:
            continue
        spans += [S(a, b, label) for a, b in _find_all(rec["text"], str(e.get("text", "")))]
    return sorted(set(spans), key=lambda s: (s.start, s.end))


async def run_method(method: str, recs: list[dict]) -> tuple[list[list[S]], dict]:
    t0 = time.time()
    info: dict = {}
    if method == "regex":
        preds = [regex_spans(r["text"]) for r in recs]
    elif method == "regex_known":
        preds = [regex_known_spans(r) for r in recs]
    elif method.startswith("llm:"):
        model = method.split(":", 1)[1]
        client = Client(concurrency=32)
        try:
            preds = await asyncio.gather(*(llm_spans(client, model, r) for r in recs))
        finally:
            await client.close()
        info = {"cost_usd": round(client.usage.cost, 4), "failures": client.usage.failures}
    else:
        raise SystemExit(f"unknown method {method}")
    info["seconds_total"] = round(time.time() - t0, 2)
    info["ms_per_doc"] = round(1000 * info["seconds_total"] / max(1, len(recs)), 2)
    return preds, info


def report(method: str, split: str, recs: list[dict], preds: list[list[S]], info: dict) -> dict:
    items = [(r["text"], gold(r), p) for r, p in zip(recs, preds)]
    result = {
        "method": method, "split": split, **info,
        "overall": evaluate(items),
        "by_lang": by_group(items, [r["lang"] for r in recs]),
        "by_source": by_group(items, [r["source"] for r in recs]),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", method)
    (RESULTS / f"{name}__{split}.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    # Per-document predictions as offsets only (no text, so nothing SafeCity-derived is stored), for paired
    # significance tests (awaazbench.significance).
    pred_dir = RESULTS / "predictions"
    pred_dir.mkdir(exist_ok=True)
    with (pred_dir / f"{name}__{split}.jsonl").open("w", encoding="utf8") as f:
        for r, ps in zip(recs, preds):
            f.write(json.dumps({"id": r["id"], "spans": [[s.start, s.end, s.label] for s in ps]}) + "\n")
    return result


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--split", default="test")
    p.add_argument("--files", nargs="*")
    p.add_argument("--methods", nargs="+", default=["regex", "regex_known"])
    a = p.parse_args()
    recs = load(a.split, a.files)
    print(f"{a.split}: {len(recs)} records")
    for m in a.methods:
        preds, info = asyncio.run(run_method(m, recs))
        res = report(m, a.split, recs, preds, info)
        o = res["overall"]
        langs = {k: v["privacy"]["recall"] for k, v in res["by_lang"].items()}
        print(f"{m:40s} strict F1 {o['strict']['f1']:.3f} | privacy recall {o['privacy']['recall']:.3f} "
              f"leak {o['privacy']['leak_rate']:.3f} char-P {o['privacy']['char_precision']:.3f} | "
              f"by lang recall {langs} | {info}")


if __name__ == "__main__":
    main()
