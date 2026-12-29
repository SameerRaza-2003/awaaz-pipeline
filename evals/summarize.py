"""Write aggregate-only summaries of the evaluation runs to evals/summaries/ (committed; no case text).

    cd backend && uv run python ../evals/summarize.py

evals/results/ holds the full per-case output and stays local (it contains generated drafts). The summaries keep
every number the documents cite, so they can be checked without rerunning anything.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "evals" / "results"
OUT = ROOT / "evals" / "summaries"

KEEP = ("model", "config", "tool_call_rate", "tool_calls_by_lang", "tool_checks_not_applicable", "tool_calls", "pii_pass_rate",
        "pii_by_lang", "pii_cases", "intake_pass_rate", "intake_by_lang", "intake_dialogues", "reply_language_rate",
        "type_accuracy", "pipeline_cost_usd", "latency_p50_s", "latency_max_s", "eval_cost_usd", "wall_s")


def agent_run(p: Path) -> dict:
    d = json.loads(p.read_text(encoding="utf8"))
    out = {k: d[k] for k in KEEP if k in d}
    pii, intake = d.get("detail", {}).get("pii", {}), d.get("detail", {}).get("intake", {})
    cases = pii.get("cases", [])
    if cases:
        published_leak = [c["clean"] and c["leaks"] and c["leaks"] != ["(no public text)"] for c in cases]
        out["pii"] = {"cases": len(cases), "pass_rate": pii.get("pass_rate"), "held_back": pii.get("held_back"),
                      "published_with_leak": round(sum(map(bool, published_leak)) / len(cases), 4),
                      "complaint_fact_coverage": pii.get("police_coverage"),
                      "outcomes": {c["id"]: {"ok": c["ok"], "published_leak": bool(pl)} for c, pl in zip(cases, published_leak)}}
    if intake.get("dialogues"):
        out["intake"] = {k: intake.get(k) for k in ("pass_rate", "reply_language_rate", "type_accuracy", "guard_trim_rate")}
        out["intake"]["style_failures"] = sum(1 for x in intake["dialogues"] if not x["style_ok"])
    return out


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for p in sorted(RES.glob("deepseek__deepseek-v4-flash*.json")):
        (OUT / p.name).write_text(json.dumps(agent_run(p), indent=1), encoding="utf8")
        print("wrote", p.name)
    comp = RES / "compare" / "summary.json"
    if comp.exists():
        d = json.loads(comp.read_text(encoding="utf8"))
        for m in d["models"]:
            m.pop("outcomes", None)
        (OUT / "model_comparison.json").write_text(json.dumps(d, indent=1), encoding="utf8")
        print("wrote model_comparison.json")
    for p in sorted(RES.glob("matching_bench__*.json")):
        (OUT / p.name).write_text(p.read_text(encoding="utf8"), encoding="utf8")
        print("wrote", p.name)


if __name__ == "__main__":
    main()
