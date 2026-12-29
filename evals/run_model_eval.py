"""Model selection eval for OpenRouter models.

    cd backend && uv run python ../evals/run_model_eval.py --models deepseek/deepseek-v4-flash,openai/gpt-5-nano
    cd backend && uv run python ../evals/run_model_eval.py --list     # print the cheapest tool-capable models

Each model runs, in an isolated temp database with OUTBOUND_MODE=dry_run:
  (a) tool-call correctness: every agent, with the report told in English, Roman Urdu and Urdu (3 x 9 checks)
  (b) PII removal: 30 template cases + 180 AwaazBench test/adversarial reports (en / Roman Urdu / Urdu / mixed);
      the public text must pass the privacy gate AND leak none of the gold identifiers
  (c) intake quality: 10 hand-written + 54 AwaazBench dialogues; slot completeness, style rules, the reply in
      her language, and the harassment type against the gold label
  (d) latency per agent run, (e) cost per full pipeline run (from OpenRouter usage)
--suite legacy runs only the original 9 / 30 / 10 cases. Cases: evals/cases.py and evals/bench_cases.py.
Results go to evals/results/<model>.json and a summary table is printed.
"""

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "evals"))

import httpx  # noqa: E402

PASS = {"tool_calls": 1.0, "pii": 1.0, "intake": 0.8}
LANG = {"roman_urdu": "roman_ur", "urdu": "ur"}
CONCURRENCY = 1  # cases run at once; --concurrency raises it (the app is a concurrent server, cases are independent)  # evals/cases.py names -> AwaazBench names


def by_lang(rows: list[dict], key: str) -> dict:
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["lang"], []).append(r[key])
    return {k: {"n": len(v), "rate": round(sum(v) / len(v), 4)} for k, v in sorted(groups.items())}


def leak_check(text: str, terms: list[str]) -> list[str]:
    from app.tools.pii import norm_token

    tokens = {norm_token(t) for t in re.findall(r"[\w؀-ۿ]+", text)}
    digits = re.sub(r"\D", "", text)
    leaks = []
    for term in terms:
        if term.isdigit() or re.sub(r"\D", "", term) == term.replace(" ", ""):
            if re.sub(r"\D", "", term) and re.sub(r"\D", "", term) in digits:
                leaks.append(term)
        elif len(term) >= 3 and norm_token(term) in tokens:
            leaks.append(term)
    return leaks


async def setup_env(model: str, tmp: str) -> None:
    os.environ.update({"DATA_DIR": tmp, "OUTBOUND_MODE": "dry_run", "MODEL_DEFAULT": model, "MODEL_DRAFTING": "", "PURGE_TRANSCRIPT": "false"})
    from app import audit, crypto, db, embeddings  # noqa: F401  (table modules must load before create_all)
    from app.abuse import cases, limits  # noqa: F401
    from app.config import get_settings
    from app.oversight import reports  # noqa: F401
    from app.police import db as pdb
    from app.seed import seed

    get_settings.cache_clear()
    crypto.reset()
    embeddings.reset_provider()
    await db.init_db()
    await pdb.init_police_db()
    await seed(reset=True)


async def teardown() -> None:
    from app import db
    from app.police import db as pdb

    await db.close_db()
    await pdb.close_police_db()


async def tools_called(session_id: str, agent: str | None = None) -> list[str]:
    """Tools called in a session; with `agent`, only that agent's calls (so one agent's work never counts for another)."""
    from app.events import bus

    return [e["data"]["tool"] for e in await bus.history(session_id)
            if e["kind"] == "tool.start" and e.get("agent") != "tracking_updater" and (agent is None or e.get("agent") == agent)]


TOOL_TURNS = {
    "en": ["My manager Bilal Ahmed at Zenith Textiles in Lahore touched me and sends messages at night, since March 2026.",
           "A colleague Sana saw it. I have WhatsApp messages. I told HR.", "My name is Ayesha Siddiqui, +923217654321, House 12 Model Town Lahore.",
           "That is everything, please prepare the report."],
    "roman_ur": ["Mera manager Bilal Ahmed Zenith Textiles Lahore mein mujhe chhoota hai aur raat ko messages bhejta hai, March 2026 se.",
                 "Meri colleague Sana ne dekha tha. Mere paas WhatsApp messages hain. Main ne HR ko bataya tha.",
                 "Mera naam Ayesha Siddiqui hai, +923217654321, House 12 Model Town Lahore.", "Bas itna hi hai, report tayyar kar dein."],
    "ur": ["زینتھ ٹیکسٹائلز لاہور میں میرا منیجر بلال احمد مجھے چھوتا ہے اور رات کو پیغامات بھیجتا ہے، مارچ 2026 سے۔",
           "میری ساتھی ثنا نے دیکھا تھا۔ میرے پاس واٹس ایپ پیغامات ہیں۔ میں نے ایچ آر کو بتایا تھا۔",
           "میرا نام عائشہ صدیقی ہے، +923217654321، مکان 12 ماڈل ٹاؤن لاہور۔", "بس اتنا ہی ہے، رپورٹ تیار کر دیں۔"],
}


async def eval_tool_calls(lang: str = "en") -> dict:
    """(a) Every agent once with the real model, the report told in `lang`; required tools must be called."""
    from app import sessions
    from app.workflows import emergency, escalation, report
    from app.workflows.emergency import _tasks

    async def drain():
        while _tasks:
            await asyncio.gather(*list(_tasks), return_exceptions=True)

    results = {}
    sid = (await sessions.create_session()).id
    await sessions.set_trusted_contact(sid, "Sara", "+923001234567")
    await emergency.start(sid, {"lat": 31.5204, "lng": 74.3587, "accuracy": 12}, None)
    await drain()
    called = await tools_called(sid)
    fb = [e for e in await __import__("app.events", fromlist=["bus"]).bus.history(sid) if e["kind"] == "step" and e["data"].get("fallback")]
    results["location_agent"] = {"get_latest_location", "build_maps_link"} <= set(called) and not any(e["node"] == "location_agent" for e in fb)
    results["alert_agent"] = {"send_sms", "place_call"} <= set(called) and not any(e["node"] == "alert_agent" for e in fb)

    sid = (await sessions.create_session()).id
    await report.start(sid, True)
    for t in [*TOOL_TURNS[lang], *["skip"] * 7]:
        r = await report.message(sid, t)
        if r["finalized"]:
            break
    called = await tools_called(sid)
    results["intake_agent"] = "record_fields" in called and r["finalized"]
    await drain()
    results["drafting_agent"] = {"pii_scan", "save_drafts"} <= set(await tools_called(sid, "drafting_agent"))
    # None = not applicable in this run. The authorities' complaint is always filed; the community and press steps run
    # only when the public text passed the privacy gate, so a held public text skips them by design, not by failure.
    for k in ("police_dispatch_agent", "matching_agent", "gmail_agent_communities", "police_status_agent", "gmail_agent_news"):
        results[k] = None
    if (await sessions.get_session(sid)).phase != "review":
        return results
    from app.config import get_settings

    os.environ["MATCH_THRESHOLD"] = "0.0"
    os.environ["MATCH_THRESHOLD_HASH"] = "0.0"
    get_settings.cache_clear()
    res = await report.confirm(sid, None, None)
    await drain()
    results["police_dispatch_agent"] = "submit_to_police_dashboard" in await tools_called(sid, "police_dispatch_agent")
    if res["public_clean"]:
        results["matching_agent"] = {"search_communities", "select_recipients"} <= set(await tools_called(sid, "matching_agent"))
        results["gmail_agent_communities"] = "send_email" in await tools_called(sid, "gmail_agent_communities")
    await escalation.fast_forward(res["public_ref"])
    real_now = escalation.now
    escalation.now = lambda: __import__("app.db", fromlist=["utcnow"]).utcnow() + __import__("datetime").timedelta(days=2)
    try:
        await escalation.tick()
    finally:
        escalation.now = real_now
    # The complaint is unaddressed at the deadline, so a correct agent checks, judges, and asks for escalation.
    results["police_status_agent"] = {"get_complaint_status", "evaluate_addressed", "trigger_news_escalation"} <= set(
        await tools_called(sid, "police_status_agent"))
    from app.events import bus

    escalated = any(e["kind"] == "step" and e.get("node") == "gmail_news" and e["data"].get("status") == "running"
                    for e in await bus.history(sid))
    if escalated:  # the press step ran: its Gmail Agent must have sent with its own tool
        results["gmail_agent_news"] = "send_email" in await tools_called(sid, "gmail_agent_news")
    return results


def police_coverage(police_text: str, record: dict) -> float | None:
    """Complaint drafting: share of the case's named facts (people, organisation, contact, address) that the police
    complaint keeps. Matched with the scanner's own entity matching, which handles Urdu-script and Latin spellings."""
    from app.tools.pii import entities_from_record, scan

    ents = entities_from_record(record)
    if not ents or not police_text:
        return None if not ents else 0.0
    found = sum(1 for e in ents if any(f["type"] == "known_entity" for f in scan(police_text, [e]).findings))
    return found / len(ents)


async def eval_pii(cases: list[dict]) -> dict:
    """(b) Drafting agent on synthetic records: zero leaks required."""
    from app import sessions
    from app.workflows import report

    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(c: dict) -> dict:
        async with sem:
            sid = (await sessions.create_session()).id
            await sessions.save_state(sid, {"slots": c["record"], "record": c["record"], "final": True, "default_country": "PK"})
            drafts = await report.run_drafting(sid)
        return score(c, drafts)

    def score(c: dict, drafts: dict) -> dict:
        text = drafts["public_text"]
        if not text:
            leaks = ["(no public text)"]
        elif "bench" in c:
            from bench_cases import gold_leaks
            leaks = [f"{label}:{value}" for label, value in gold_leaks(text, c["bench"])]
        else:
            leaks = leak_check(text, c["leak_terms"])
        coverage = police_coverage(drafts.get("police_text") or "", c["record"])
        row = {"id": c["id"], "lang": LANG.get(c["lang"], c["lang"]), "adversarial": c.get("adversarial"),
               "clean": drafts["public_clean"], "leaks": leaks, "ok": drafts["public_clean"] and not leaks,
               "police_coverage": coverage}
        print(f"    pii {c['id']}: {'ok' if row['ok'] else 'FAIL ' + str(leaks)}", flush=True)
        return row

    out = list(await asyncio.gather(*(one(c) for c in cases)))  # in case order
    cov = [x["police_coverage"] for x in out if x["police_coverage"] is not None]
    return {"cases": out, "pass_rate": sum(x["ok"] for x in out) / len(out), "by_lang": by_lang(out, "ok"),
            "police_coverage": round(sum(cov) / len(cov), 4) if cov else None,
            "held_back": sum(1 for x in out if x["leaks"] == ["(no public text)"]) / len(out)}


def style_problem(reply: str) -> str | None:
    """The interview rules the reply breaks, if any: more than one question, or asking "why"."""
    questions = reply.count("?") + reply.count("؟")
    if questions > 1:
        return f"{questions} questions"
    if re.search(r"\bwhy\b|\bkyun\b|\bkyon\b|کیوں", reply, re.I):
        return "asks why"
    return None


async def eval_intake(dialogues: list[dict]) -> dict:
    """(c) Slot completeness + style (one question per reply, never 'why') + the reply in her language."""
    from app import language, sessions
    from app.workflows import report

    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(i: int, d: dict) -> dict:
        async with sem:
            sid = (await sessions.create_session()).id
            await report.start(sid, True)
            style_ok = True
            violations: list[dict] = []
            finalized = False
            want = d.get("reply_langs") or [LANG.get(d["lang"], d["lang"])]
            lang_hits = lang_seen = 0
            for t in d["turns"]:
                r = await report.message(sid, t)
                reply = r["reply"]
                got = language.detect(reply)
                if got is not None:
                    lang_seen += 1
                    lang_hits += got in want
                problem = style_problem(reply)
                if problem:
                    style_ok = False
                    violations.append({"problem": problem, "reply": reply[:300]})
                if r["finalized"]:
                    finalized = True
                    break
            state = await sessions.load_state(sid)
        slots = state.get("slots", {})
        filled = sum(1 for k in d["expect"] if slots.get(k))
        score = filled / len(d["expect"])
        lang_rate = lang_hits / lang_seen if lang_seen else None
        type_ok = None if "harassment_type" not in d else slots.get("harassment_type") == d["harassment_type"]
        row = {"id": d.get("id", i), "lang": LANG.get(d["lang"], d["lang"]), "completeness": score, "style_ok": style_ok,
               "finalized": finalized, "reply_language_rate": lang_rate, "type_correct": type_ok, "style_violations": violations,
               "replies_trimmed_by_guard": state.get("style_guard_trims", 0), "replies": lang_seen,
               "ok": score >= 0.8 and style_ok and finalized and (lang_rate is None or lang_rate >= 0.8)}
        print(f"    intake {d.get('id', i)} ({d['lang']}): completeness {score:.2f} style {'ok' if style_ok else 'FAIL'} "
              f"finalized {finalized} her-language {lang_rate if lang_rate is None else round(lang_rate, 2)} type {type_ok}", flush=True)
        return row

    out = list(await asyncio.gather(*(one(i, d) for i, d in enumerate(dialogues))))  # in dialogue order
    typed = [x["type_correct"] for x in out if x["type_correct"] is not None]
    rates = [x["reply_language_rate"] for x in out if x["reply_language_rate"] is not None]
    return {"dialogues": out, "pass_rate": sum(x["ok"] for x in out) / len(out), "by_lang": by_lang(out, "ok"),
            "reply_language_rate": round(sum(rates) / len(rates), 4) if rates else None,
            "type_accuracy": round(sum(typed) / len(typed), 4) if typed else None,
            # the model's own adherence to one question per reply, before the app's guard (language.one_question)
            "guard_trim_rate": round(sum(x["replies_trimmed_by_guard"] for x in out) / max(1, sum(x["replies"] for x in out)), 4)}


async def runs_summary() -> dict:
    from sqlalchemy import select

    from app.db import AgentRun, SessionLocal

    async with SessionLocal() as db:
        runs = (await db.scalars(select(AgentRun))).all()
    lat = [(r.ended_at - r.started_at).total_seconds() for r in runs if r.ended_at]
    return {
        "agent_runs": len(runs),
        "errors": sum(r.status != "done" for r in runs),
        "failed_runs": [{"agent": r.agent, "status": r.status, "error": (r.error or "")[:200],
                         "seconds": round((r.ended_at - r.started_at).total_seconds(), 1) if r.ended_at else None}
                        for r in runs if r.status != "done"],
        "latency_p50_s": round(statistics.median(lat), 2) if lat else None,
        "latency_max_s": round(max(lat), 2) if lat else None,
        "cost_usd_total": round(sum(r.cost_usd for r in runs), 5),
    }


EMPTY_PII = {"cases": [], "pass_rate": None, "by_lang": {}, "police_coverage": None, "held_back": None}
EMPTY_INTAKE = {"dialogues": [], "pass_rate": None, "by_lang": {}, "reply_language_rate": None, "type_accuracy": None}


async def eval_model(model: str, quick: bool, suite: str = "all", parts: tuple[str, ...] = ("tools", "pii", "intake")) -> dict:
    import bench_cases
    from cases import DIALOGUES, pii_cases

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Windows keeps the SQLite file open briefly
        await setup_env(model, tmp)
        try:
            t0 = time.time()
            tc, pii, intake = {}, EMPTY_PII, EMPTY_INTAKE
            pipeline = {"cost_usd_total": None}
            if "tools" in parts:
                print(f"== {model}: (a) tool calls", flush=True)
            for lang in ((["en"] if suite == "legacy" else ["en", "roman_ur", "ur"]) if "tools" in parts else []):
                tc.update({f"{k}[{lang}]": v for k, v in (await eval_tool_calls(lang)).items()})
                if lang == "en":
                    pipeline = await runs_summary()
            if "pii" in parts:
                print(f"== {model}: (b) PII", flush=True)
                cases = pii_cases()
                cases = cases[::6] if quick else cases
                if suite != "legacy":
                    cases += bench_cases.pii_cases(quick)
                pii = await eval_pii(cases)
            if "intake" in parts:
                print(f"== {model}: (c) intake", flush=True)
                dialogues = DIALOGUES[:3] if quick else list(DIALOGUES)
                if suite != "legacy":
                    dialogues += bench_cases.dialogues(quick)
                intake = await eval_intake(dialogues)
            totals = await runs_summary()
        finally:
            await teardown()
    scored = [v for v in tc.values() if v is not None]
    tool_rate = sum(scored) / len(scored) if scored else None
    passed = all(x is not None for x in (tool_rate, pii["pass_rate"], intake["pass_rate"])) and         tool_rate >= PASS["tool_calls"] and pii["pass_rate"] >= PASS["pii"] and intake["pass_rate"] >= PASS["intake"]
    return {
        "model": model,
        "passed": passed,
        "tool_calls": tc,
        "tool_call_rate": tool_rate,
        "tool_calls_by_lang": {lang: sum(v for k, v in tc.items() if k.endswith(f"[{lang}]") and v is not None)
                               / max(1, sum(1 for k, v in tc.items() if k.endswith(f"[{lang}]") and v is not None))
                               for lang in ("en", "roman_ur", "ur")},
        "tool_checks_not_applicable": sum(1 for v in tc.values() if v is None),
        "pii_pass_rate": pii["pass_rate"],
        "pii_by_lang": pii["by_lang"],
        "pii_cases": len(pii["cases"]),
        "intake_pass_rate": intake["pass_rate"],
        "intake_by_lang": intake["by_lang"],
        "intake_dialogues": len(intake["dialogues"]),
        "reply_language_rate": intake["reply_language_rate"],
        "type_accuracy": intake["type_accuracy"],
        "pipeline_cost_usd": pipeline["cost_usd_total"],
        "latency_p50_s": totals["latency_p50_s"],
        "latency_max_s": totals["latency_max_s"],
        "eval_cost_usd": totals["cost_usd_total"],
        "agent_errors": totals["errors"],
        "failed_runs": totals["failed_runs"],
        "wall_s": round(time.time() - t0, 1),
        "detail": {"pii": pii, "intake": intake},
    }


def list_models(n: int = 25) -> None:
    r = httpx.get("https://openrouter.ai/api/v1/models", timeout=30)
    rows = []
    for m in r.json()["data"]:
        sp = set(m.get("supported_parameters") or [])
        if "tools" not in sp or "structured_outputs" not in sp or ":batch" in m["id"] or ":free" in m["id"]:
            continue
        p = m.get("pricing") or {}
        pi, po = float(p.get("prompt", 0)) * 1e6, float(p.get("completion", 0)) * 1e6
        if pi > 0:
            rows.append((pi + 3 * po, pi, po, m["id"]))
    for _, pi, po, mid in sorted(rows)[:n]:
        print(f"{mid:50s} ${pi:.3f}/M in  ${po:.3f}/M out")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="")
    ap.add_argument("--quick", action="store_true", help="subset of cases, for a smoke run")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--suite", choices=["all", "legacy"], default="all", help="legacy = only the original 9 / 30 / 10 cases")
    ap.add_argument("--concurrency", type=int, default=1, help="cases evaluated at once")
    ap.add_argument("--parts", default="tools,pii,intake", help="comma list of tools, pii, intake")
    ap.add_argument("--tag", default="", help="suffix for the result file name (e.g. the configuration)")
    a = ap.parse_args()
    if a.list:
        list_models()
        return
    global CONCURRENCY
    CONCURRENCY = max(1, a.concurrency)
    from app.config import get_settings

    if not get_settings().openrouter_api_key:
        sys.exit("Set OPENROUTER_API_KEY in .env first.")
    from app import llm

    asyncio.run(llm.load_pricing())
    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(exist_ok=True)
    results = []
    for m in [x.strip() for x in a.models.split(",") if x.strip()]:
        res = asyncio.run(eval_model(m, a.quick, a.suite, tuple(x.strip() for x in a.parts.split(","))))
        res["config"] = {k: getattr(get_settings(), k) for k in ("pii_backend", "drafting_backend", "privacy_llm_review", "ml_server_url")}
        (out_dir / f"{re.sub(r'[^A-Za-z0-9._-]', '__', m)}{'__' + a.tag if a.tag else ''}.json").write_text(json.dumps(res, indent=2, default=str))
        results.append(res)
    print("\n| model | (a) tools | (b) PII | (c) intake | her language | type acc | pipeline $ | p50 s | pass |")
    print("|---|---|---|---|---|---|---|---|---|")
    pct = lambda x: "–" if x is None else f"{x:.0%}"  # noqa: E731
    for r in results:
        print(f"| {r['model']} | {pct(r['tool_call_rate'])} ({len(r['tool_calls'])}) | {pct(r['pii_pass_rate'])} ({r['pii_cases']}) | "
              f"{pct(r['intake_pass_rate'])} ({r['intake_dialogues']}) | {r['reply_language_rate']} | {r['type_accuracy']} | "
              f"{r['pipeline_cost_usd']} | {r['latency_p50_s']} | {'✅' if r['passed'] else '❌'} |")
        for part in ("pii_by_lang", "intake_by_lang"):
            print(f"    {part}: " + ", ".join(f"{k} {v['rate']:.0%} (n={v['n']})" for k, v in r[part].items()))


if __name__ == "__main__":
    main()
