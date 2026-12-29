"""Duplicate-report pairs: for a base record, an LLM writes (a) a second account of the SAME event by
another person and (b) a NEAR-MISS: a different incident with the same type, city and setting.

    uv run python -m awaazbench.dupes --split train --n 2500

Pairs (base summary, same summary) are positives; (base, near-miss) are hard negatives. Easy negatives
(other records of the same type and city) are added at training/eval time. Output: dupes_<split>.jsonl.
"""

import argparse
import asyncio
import json
import random
from pathlib import Path

from tqdm.asyncio import tqdm

from .generate import LANG_TEXT, MODELS
from .llm import Client, LLMError
from .validate import detect_lang

DATA = Path(__file__).resolve().parents[1] / "data" / "awaazbench"

SYSTEM = """You help build a dataset for detecting duplicate harassment reports: the same incident reported
twice by different people. You get one report and its public summary. Return JSON:
{
  "same": {"narrative": "...", "summary": "..."},
  "different": {"narrative": "...", "summary": "..."}
}
"same": a second, independent account of THE SAME incident by another person (a friend, sibling, witness or
the survivor writing again days later). Same harasser, place, time and acts, but told differently: other
order, other details remembered, other words, possibly vaguer or angrier. Write it in the language given.
"different": a DIFFERENT incident that only looks similar: same city, same kind of harassment and a similar
setting, but a different harasser, different time and a clearly different sequence of events. Write it in
the language given.
Each summary: 60-120 words of plain English, third person, no names, numbers, handles, addresses or
specific places below city level (the city may be named). No tags or brackets anywhere."""


def prompt(rec: dict, lang_same: str, lang_diff: str) -> str:
    return (f"Report:\n\"\"\"\n{rec['text']}\n\"\"\"\nPublic summary:\n\"\"\"\n{rec['summary']}\n\"\"\"\n"
            f"City: {rec['meta'].get('city', 'unknown')}\nHarassment type: {rec.get('harassment_type')}\n"
            f"Language for \"same\": {LANG_TEXT[lang_same]}\nLanguage for \"different\": {LANG_TEXT[lang_diff]}")


def ok(part: dict) -> bool:
    n, s = str(part.get("narrative", "")), str(part.get("summary", ""))
    return len(n.split()) >= 25 and len(s.split()) >= 30 and "[[" not in n + s


async def make(client: Client, rec: dict, models: list[str], offset: int, rng: random.Random) -> dict | None:
    langs = list(LANG_TEXT)
    lang_same, lang_diff = rng.choice(langs), rng.choice(langs)
    for attempt in range(2):
        model = models[(offset + attempt) % len(models)]
        try:
            out = await client.json(model, SYSTEM, prompt(rec, lang_same, lang_diff), temperature=0.9)
        except LLMError:
            continue
        same, diff = out.get("same") or {}, out.get("different") or {}
        if isinstance(same, dict) and isinstance(diff, dict) and ok(same) and ok(diff):
            return {"base_id": rec["id"], "split": rec["split"], "model": model,
                    "harassment_type": rec.get("harassment_type"), "city": rec["meta"].get("city"),
                    "base": {"text": rec["text"], "summary": rec["summary"], "lang": rec["lang"]},
                    "same": {"text": same["narrative"], "summary": same["summary"], "lang": detect_lang(same["narrative"])},
                    "different": {"text": diff["narrative"], "summary": diff["summary"],
                                  "lang": detect_lang(diff["narrative"])}}
    return None


async def run(split: str, n: int, concurrency: int) -> None:
    base = [json.loads(line) for line in (DATA / f"{split}.jsonl").open(encoding="utf8")]
    rng = random.Random(f"dupes-{split}")
    rng.shuffle(base)
    out_path = DATA / f"dupes_{split}.jsonl"
    done = {json.loads(line)["base_id"] for line in out_path.open(encoding="utf8")} if out_path.exists() else set()
    todo = [r for r in base[:n] if r["id"] not in done]
    models = MODELS[split]
    client = Client(concurrency=concurrency)
    sem = asyncio.Semaphore(concurrency)

    async def one(i: int, r: dict):
        async with sem:
            return await make(client, r, models, i, random.Random(f"{split}-{r['id']}"))

    kept = 0
    try:
        with out_path.open("a", encoding="utf8") as f:
            for fut in tqdm.as_completed([one(i, r) for i, r in enumerate(todo)], total=len(todo)):
                row = await fut
                if row:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    kept += 1
    finally:
        await client.close()
    print(f"{split}: kept {kept}/{len(todo)}, cost ${client.usage.cost:.3f}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--split", required=True, choices=["train", "dev", "test"])
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--concurrency", type=int, default=32)
    a = p.parse_args()
    asyncio.run(run(a.split, a.n, a.concurrency))


if __name__ == "__main__":
    main()
