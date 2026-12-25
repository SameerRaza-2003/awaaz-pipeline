"""Abuse safeguards evaluation on invented cases: which submissions the Misuse Agent sends to a person, and which reports
are linked as the same event.

    cd backend && uv run python ../evals/misuse_eval.py [--runs 3]

Needs OPENROUTER_API_KEY. Nothing is sent to anyone: only the model and the embedding provider are called.
"""

import argparse
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from misuse_cases import DIFFERENT, SAME, SUBMISSIONS  # noqa: E402


async def linking() -> bool:
    from app.abuse.cases import similar_story
    from app.embeddings import embed_with_fallback

    pairs = SAME + DIFFERENT
    provider, v = await embed_with_fallback([t for p in pairs for t in p])
    linked = [similar_story({"provider": provider, "vec": v[2 * i]}, {"provider": provider, "vec": v[2 * i + 1]}) is not None for i in range(len(pairs))]
    found, wrong = sum(linked[: len(SAME)]), sum(linked[len(SAME) :])
    print(f"Linking ({provider}): {found}/{len(SAME)} retold events linked, {wrong}/{len(DIFFERENT)} different events wrongly linked")
    return wrong == 0 and found >= len(SAME) - 1


async def judging(runs: int) -> bool:
    from app.agents.misuse import judge

    gate = asyncio.Semaphore(10)

    async def one(facts, text):
        async with gate:
            return await judge(facts, text)

    ok = total = 0
    jobs = [(name, want, asyncio.gather(*(one(facts, text) for _ in range(runs)), return_exceptions=True)) for name, want, facts, text in SUBMISSIONS]
    for name, want, job in jobs:
        answers = await job
        hits = sum(not isinstance(a, BaseException) and a.suspicious == want for a in answers)
        ok, total = ok + hits, total + runs
        last = answers[-1]
        note = f"{type(last).__name__}: {last}" if isinstance(last, BaseException) else f"{','.join(last.signs) or '-'}: {last.explanation}"
        print(f"{'PASS' if hits == runs else 'FAIL'} {hits}/{runs} {'review ' if want else 'let go '} {name}\n       {note}")
    print(f"\nJudging: {ok}/{total} as expected")
    return ok == total


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["DATA_DIR"] = tmp
        from app import db
        from app.config import get_settings

        get_settings.cache_clear()
        print(f"model: {get_settings().model_default}")
        await db.init_db()
        results = await asyncio.gather(linking(), judging(a.runs))
        await db.close_db()
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
