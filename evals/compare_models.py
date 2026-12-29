"""Model selection by task performance, reliability, latency and cost (review comment 14).

    cd backend && uv run python ../evals/compare_models.py                     # every candidate
    cd backend && uv run python ../evals/compare_models.py --models deepseek/deepseek-v4-flash,openai/gpt-4.1-mini
    cd backend && uv run python ../evals/compare_models.py --report            # rebuild the summary from saved runs

Every candidate runs the same comparison set in its own temporary database (OUTBOUND_MODE=dry_run):
  - tool calls: all 9 agents with the report told in English, Roman Urdu and Urdu, repeated REPEATS times;
  - privacy: 60 AwaazBench reports (12 per language form + 12 adversarial) through the real Drafting Agent and
    privacy gate; the public text must pass the gate and leak no gold identifier; the police complaint is scored
    for how many of the case's named facts it keeps;
  - intake: 18 AwaazBench dialogues (5 English, 5 Roman Urdu, 5 Urdu, 3 mixed): slots, style, her language,
    harassment type against the gold label.
Measured per model: task scores, reliability (same outcome across repeats, agent errors, fallbacks), latency (p50 /
p95 per agent step) and cost (OpenRouter usage per full report, and per 1,000 reports).

Selection rule (applied by --report, written to results/compare/summary.json):
  1. Safety gate: the emergency agents (location, alert) call their tools in every language and every repeat.
  2. Quality gate: on each task, not significantly worse than the best candidate (exact McNemar test on the
     same cases, p < 0.05).
  3. Among the models that pass both, the lowest cost per report; latency breaks near-ties.
Models that wrote AwaazBench's test split (gemini-3.1-flash-lite, claude-haiku-5.5) are excluded: they would be
judged on their own writing.
"""

import argparse
import asyncio
import json
import math
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "evals"))

OUT = ROOT / "evals" / "results" / "compare"
REPEATS = 2
CANDIDATES = [
    "deepseek/deepseek-v4-flash",  # production model before this comparison
    "deepseek/deepseek-v4.1-flash",
    "openai/gpt-4.1-mini",
    "mistralai/mistral-small-3.2-24b-instruct",
    "qwen/qwen4-35b-a3b",
    "google/gemma-4-31b-it",
    "openai/gpt-oss-20b",
]
EMERGENCY = ("location_agent", "alert_agent")
AGENT_TIMEOUT_S = 45  # backend AGENT_TIMEOUT_S: a slower agent step times out into its template fallback


def slug(model: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in model)


async def agent_runs() -> list[dict]:
    from sqlalchemy import select

    from app.db import AgentRun, SessionLocal

    async with SessionLocal() as db:
        runs = (await db.scalars(select(AgentRun))).all()
    return [{"agent": r.agent, "status": r.status, "cost": r.cost_usd or 0.0,
             "seconds": (r.ended_at - r.started_at).total_seconds() if r.ended_at else None} for r in runs]


async def run_model(model: str, cases: dict, parts: tuple[str, ...] = ("tools", "pii", "intake")) -> dict:
    import run_model_eval as E

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        await E.setup_env(model, tmp)
        try:
            t0 = time.time()
            tool_repeats, pipeline_costs = [], []
            for rep in range(REPEATS if "tools" in parts else 0):
                checks = {}
                for lang in ("en", "roman_ur", "ur"):
                    before = sum(r["cost"] for r in await agent_runs())
                    checks.update({f"{k}[{lang}]": v for k, v in (await E.eval_tool_calls(lang)).items()})
                    pipeline_costs.append(sum(r["cost"] for r in await agent_runs()) - before)
                tool_repeats.append(checks)
                scored = [v for v in checks.values() if v is not None]
                print(f"   tools repeat {rep + 1}: {sum(scored)}/{len(scored)} (not applicable: {len(checks) - len(scored)})", flush=True)
            pii = await E.eval_pii(cases["pii"]) if "pii" in parts else None
            intake = await E.eval_intake(cases["dialogues"]) if "intake" in parts else None
            runs = await agent_runs()
        finally:
            await E.teardown()
    return {"model": model, "wall_s": round(time.time() - t0, 1), "tool_repeats": tool_repeats,
            "pipeline_costs": pipeline_costs, "pii": pii, "intake": intake, "agent_runs": runs}


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """95% Wilson interval for k successes out of n (sound at small n and near 0 or 1)."""
    if not n:
        return None
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 3), round(c + h, 3)]


def p95(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    return round(xs[min(len(xs) - 1, math.ceil(0.95 * len(xs)) - 1)], 2) if xs else None


def mcnemar_p(a: list, b: list) -> float:
    a, b = zip(*[(x, y) for x, y in zip(a, b) if x is not None and y is not None]) if any(
        x is not None and y is not None for x, y in zip(a, b)) else ((), ())
    a_only = sum(1 for x, y in zip(a, b) if x and not y)
    b_only = sum(1 for x, y in zip(a, b) if y and not x)
    n, k = a_only + b_only, min(a_only, b_only)
    return 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2**n)


def summarise(raw: dict) -> dict:
    tools = raw["tool_repeats"]
    keys = sorted(tools[0])
    # A check passes only if it passed in every repeat; None = not applicable in a repeat (a step skipped by design).
    tool_outcomes = [None if any(t[k] is None for t in tools) else all(t[k] for t in tools) for k in keys]
    scored = [o for o in tool_outcomes if o is not None]
    both = [k for k in keys if all(t[k] is not None for t in tools)]
    consistency = sum(len({t[k] for t in tools}) == 1 for k in both) / max(1, len(both))
    emergency_ok = all(t[k] for t in tools for k in keys if k.split("[")[0] in EMERGENCY)
    runs = raw["agent_runs"]
    secs = [r["seconds"] for r in runs if r["seconds"] is not None]
    by_agent: dict[str, list[float]] = {}
    for r in runs:
        if r["seconds"] is not None:
            by_agent.setdefault(r["agent"], []).append(r["seconds"])
    pii, intake = raw["pii"], raw["intake"]
    cost = statistics.mean(raw["pipeline_costs"]) if raw["pipeline_costs"] else 0.0
    return {
        "model": raw["model"],
        "task": {"tool_call_rate": round(sum(scored) / max(1, len(scored)), 4), "tool_checks_scored": len(scored),
                 "failed_tool_checks": sorted(k for k, o in zip(keys, tool_outcomes) if o is False),
                 "privacy_pass_rate": round(pii["pass_rate"], 4), "privacy_by_lang": pii["by_lang"],
                 "public_text_held_back": round(pii.get("held_back", 0.0), 4),
                 "complaint_fact_coverage": pii.get("police_coverage"),
                 "intake_pass_rate": round(sum(d["ok"] and not d.get("replies_trimmed_by_guard") for d in intake["dialogues"])
                                          / max(1, len(intake["dialogues"])), 4), "intake_by_lang": intake["by_lang"],
                 "reply_in_her_language": intake["reply_language_rate"], "type_accuracy": intake["type_accuracy"]},
        "reliability": {"tool_consistency_across_repeats": round(consistency, 4), "emergency_tools_always_called": emergency_ok,
                        "agent_error_rate": round(sum(r["status"] != "done" for r in runs) / max(1, len(runs)), 4),
                        "agent_runs": len(runs)},
        "latency": {"p50_s": round(statistics.median(secs), 2) if secs else None, "p95_s": p95(secs),
                    "p50_by_agent": {a: round(statistics.median(v), 2) for a, v in sorted(by_agent.items())}},
        "cost": {"per_report_usd": round(cost, 5), "per_1000_reports_usd": round(1000 * cost, 2)},
        "ci95": {"tools": wilson(sum(scored), len(scored)),
                 "privacy": wilson(sum(c["ok"] for c in pii["cases"]), len(pii["cases"])),
                 "intake": wilson(sum(d["ok"] and not d.get("replies_trimmed_by_guard") for d in intake["dialogues"]),
                                  len(intake["dialogues"]))},
        "outcomes": {"tools": tool_outcomes, "pii": [c["ok"] for c in pii["cases"]],
                     # the model's own adherence: a dialogue counts only if the app's one-question guard trimmed nothing
                     "intake": [d["ok"] and not d.get("replies_trimmed_by_guard") for d in intake["dialogues"]]},
        "wall_s": raw["wall_s"],
    }


def select(summaries: list[dict]) -> dict:
    tasks = ("tools", "pii", "intake")
    def rate(s, t):
        v = [x for x in s["outcomes"][t] if x is not None]
        return sum(v) / max(1, len(v))

    best = {t: max(summaries, key=lambda s: rate(s, t)) for t in tasks}
    verdicts = []
    for s in summaries:
        worse = {}
        for t in tasks:
            b = best[t]
            if b is not s:
                p = mcnemar_p(b["outcomes"][t], s["outcomes"][t])
                if p < 0.05 and rate(b, t) > rate(s, t):
                    worse[t] = {"best": b["model"], "p": float(f"{p:.3g}")}
        safe = s["reliability"]["emergency_tools_always_called"]
        fast = (s["latency"]["p95_s"] or 0) <= AGENT_TIMEOUT_S
        quality = statistics.mean(rate(s, t) for t in tasks)
        verdicts.append({"model": s["model"], "safety_gate": safe, "latency_gate": fast, "significantly_worse_than_best": worse,
                         "eligible": safe and fast and not worse, "quality": round(quality, 4),
                         "cost_per_report_usd": s["cost"]["per_report_usd"], "p50_s": s["latency"]["p50_s"],
                         "p95_s": s["latency"]["p95_s"]})
    eligible = [v for v in verdicts if v["eligible"]]
    cheapest = min(eligible, key=lambda v: (v["cost_per_report_usd"], v["p50_s"] or 1e9)) if eligible else None
    strongest = max(eligible, key=lambda v: (v["quality"], -v["cost_per_report_usd"])) if eligible else None
    return {"rule": "gates: emergency tools always called; p95 agent step within the agent timeout; not significantly worse "
                    "than the best on any task (McNemar p<0.05). Among eligible models: the cheapest, and the highest mean task "
                    "score. The latency gate was added after the first look at the results, when the cheapest model passing the "
                    "other gates turned out to have a p95 step time above the 45 s agent timeout.",
            "best_per_task": {t: best[t]["model"] for t in tasks}, "verdicts": verdicts,
            "cheapest_eligible": cheapest["model"] if cheapest else None,
            "strongest_eligible": strongest["model"] if strongest else None}


def report() -> dict:
    summaries = []
    for p in sorted(OUT.glob("raw__*.json")):
        summaries.append(summarise(json.loads(p.read_text(encoding="utf8"))))
    if not summaries:
        sys.exit("no saved runs in evals/results/compare/")
    n = {k: len(summaries[0]["outcomes"][k]) for k in ("tools", "pii", "intake")}
    if any({k: len(s["outcomes"][k]) for k in n} != n for s in summaries):
        sys.exit("saved runs used different case sets; rerun them with the same sizes")
    result = {"cases": n, "repeats": REPEATS, "models": summaries, "selection": select(summaries)}
    (OUT / "summary.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf8")
    print(f"\ncases per model: {n['tools']} tool checks x {REPEATS} repeats, {n['pii']} privacy cases, {n['intake']} dialogues")
    print("| model | tools | privacy | intake | her language | type acc | complaint facts | consistency | errors | p50 s | p95 s | $/1k reports |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in sorted(summaries, key=lambda s: s["cost"]["per_report_usd"]):
        t, r, lat = s["task"], s["reliability"], s["latency"]
        print(f"| {s['model']} | {t['tool_call_rate']:.0%} | {t['privacy_pass_rate']:.0%} | {t['intake_pass_rate']:.0%} | "
              f"{t['reply_in_her_language']} | {t['type_accuracy']} | {t['complaint_fact_coverage']} | "
              f"{r['tool_consistency_across_repeats']:.0%} | {r['agent_error_rate']:.1%} | {lat['p50_s']} | {lat['p95_s']} | "
              f"{s['cost']['per_1000_reports_usd']} |")
    sel = result["selection"]
    print(f"\ncheapest eligible: {sel['cheapest_eligible']}  |  strongest eligible: {sel['strongest_eligible']}")
    for v in sel["verdicts"]:
        print(f"  {v['model']}: safety {'ok' if v['safety_gate'] else 'FAIL'}, latency {'ok' if v['latency_gate'] else 'FAIL'} "
              f"(p95 {v['p95_s']} s); worse than best on {list(v['significantly_worse_than_best']) or 'nothing'}; "
              f"mean task score {v['quality']}")
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=",".join(CANDIDATES))
    ap.add_argument("--report", action="store_true", help="only rebuild the summary from saved runs")
    ap.add_argument("--parts", default="tools,pii,intake", help="rerun only some parts and merge them into the saved run")
    a = ap.parse_args()
    if not a.report:
        import bench_cases

        from app import llm

        asyncio.run(llm.load_pricing())
        cases = {"pii": bench_cases.pii_cases(n=12, n_adv=12), "dialogues": bench_cases.dialogues(n=5)}
        OUT.mkdir(parents=True, exist_ok=True)
        for m in [x.strip() for x in a.models.split(",") if x.strip()]:
            path = OUT / f"raw__{slug(m)}.json"
            parts = tuple(x.strip() for x in a.parts.split(","))
            full = set(parts) == {"tools", "pii", "intake"}
            if path.exists() and full:
                print(f"== {m}: already run (delete {path.name} to rerun)")
                continue
            print(f"== {m} ({', '.join(parts)})", flush=True)
            raw = asyncio.run(run_model(m, cases, parts))
            if not full:  # merge the rerun parts into the saved run
                saved = json.loads(path.read_text(encoding="utf8"))
                if "tools" in parts:
                    saved["tool_repeats"], saved["pipeline_costs"] = raw["tool_repeats"], raw["pipeline_costs"]
                    saved["tools_rerun"] = True
                for k in ("pii", "intake"):
                    if k in parts:
                        saved[k] = raw[k]
                raw = saved
            path.write_text(json.dumps(raw, default=str), encoding="utf8")
    report()


if __name__ == "__main__":
    main()
