"""Matching evaluation through the backend's own matcher (tools/similarity.py).

    cd backend && uv run python ../evals/matching_eval.py            # 6 sanity cases on the seeded communities
    cd backend && uv run python ../evals/matching_eval.py --bench    # 756 AwaazBench test cases, 40 communities
Uses the configured EMBEDDING_PROVIDER (set EMBEDDING_PROVIDER=local and ML_SERVER_URL for the fine-tuned encoders).
--bench loads the 40-community catalogue (ml/awaazbench/communities.py) into a temporary database and scores the
public summaries of the test reports (written from English, Roman Urdu, Urdu and mixed narratives) against it.
"""

import argparse
import asyncio
import json
import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "evals"))

CASES = [
    ("A senior manager at a private company in Lahore repeatedly made unwelcome comments to an employee and touched her "
     "without consent at the office. She complained to HR.", "Workplace Dignity Collective"),
    ("A university student reports that a professor made sexual remarks in class and sent messages asking her to meet "
     "privately, threatening her grades.", "Campus Voices Alliance"),
    ("A woman reports that an unknown account created a fake profile with her pictures on Instagram and is sending "
     "abusive messages and blackmail threats.", "Digital Safety Circle"),
    ("A woman was groped by a passenger on a crowded metro bus and later followed by the rickshaw driver from the bus stop.",
     "Commuter Women's Forum"),
    ("A woman reports that men in a market followed her, catcalled and blocked her path in the street in the evening.",
     "Safe Streets Network"),
    ("A woman reports harassment and threats by her in-laws and husband inside the family home.", "Home Safe Rights Group"),
]


async def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DATA_DIR"] = tmp
        from app import db
        from app.config import get_settings
        from app.seed import seed
        from app.tools.similarity import score_communities, select_recipients

        get_settings.cache_clear()
        await db.init_db()
        info = await seed(reset=True)
        print(f"embedding provider: {info['embedding_provider']}, threshold {get_settings().match_threshold}")
        ok = 0
        for text, expected in CASES:
            scores = await score_communities(text, "PK")
            top = scores[0]
            hit = top["name"].startswith(expected)
            ok += hit
            chosen = [s["name"].split(" (")[0] for s in select_recipients(scores)]
            print(f"{'✓' if hit else '✗'} expected {expected:30s} top {top['name'].split(' (')[0]:30s} {top['score']:.3f}  selected={chosen}")
        await db.close_db()
    print(f"\n{ok}/{len(CASES)} ranked the expected community first")
    return 0 if ok == len(CASES) else 1


async def bench(quick: bool) -> int:
    from bench_cases import matching_queries

    from awaazbench.communities import CATALOGUE

    queries = matching_queries(quick)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["DATA_DIR"] = tmp
        from app import db, embeddings
        from app.config import get_settings
        from app.tools.similarity import score_communities, select_recipients

        get_settings.cache_clear()
        embeddings.reset_provider()
        await db.init_db()
        async with db.SessionLocal() as s:
            for i, c in enumerate(CATALOGUE):
                s.add(db.Community(name=c.name, email=f"c{i}@example.org", description=c.description,
                                   countries="GLOBAL" if "GLOBAL" in c.regions else "PK"))
            await s.commit()
        rows, by_lang = [], {}
        provider = None
        for q in queries:
            scores = await score_communities(q["text"], "PK")
            provider = scores[0].get("provider") if scores else provider
            ranked = [x["name"] for x in scores]
            rels = [q["rels"].get(n, 0) for n in ranked]
            ideal = sorted(q["rels"].values(), reverse=True)
            dcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:5]))
            idcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(ideal[:5]))
            chosen = {x["name"] for x in select_recipients(scores)}
            gold = {n for n, r in q["rels"].items() if r == 2}
            row = {"ndcg5": dcg / idcg, "p1": float(rels[0] == 2), "tp": len(chosen & gold), "fp": len(chosen - gold),
                   "fn": len(gold - chosen)}
            rows.append(row)
            by_lang.setdefault(q["lang"], []).append(row)
        await db.close_db()

    def summary(rs):
        tp, fp, fn = (sum(r[k] for r in rs) for k in ("tp", "fp", "fn"))
        p, r = tp / max(1, tp + fp), tp / max(1, tp + fn)
        return {"n": len(rs), "ndcg@5": round(sum(x["ndcg5"] for x in rs) / len(rs), 4),
                "p@1": round(sum(x["p1"] for x in rs) / len(rs), 4), "selection_precision": round(p, 4),
                "selection_recall": round(r, 4), "selection_f1": round(2 * p * r / (p + r) if p + r else 0, 4)}

    out = {"provider": provider, "overall": summary(rows), "by_source_language": {k: summary(v) for k, v in sorted(by_lang.items())}}
    print(json.dumps(out, indent=1))
    res = ROOT / "evals" / "results"
    res.mkdir(exist_ok=True)
    (res / f"matching_bench__{str(provider).replace(':', '_').replace('/', '_')}.json").write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    raise SystemExit(asyncio.run(bench(a.quick) if a.bench else main()))
