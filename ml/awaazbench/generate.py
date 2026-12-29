"""Generate synthetic AwaazBench records with an LLM.

    uv run python -m awaazbench.generate --split train --n 6000
    uv run python -m awaazbench.generate --split test --n 800

Output: data/awaazbench/<split>.jsonl (accepted) and <split>.rejects.jsonl (every failed
attempt with its reason). Re-running resumes: indices already accepted are skipped.
"""

import argparse
import asyncio
import collections
import json
import random
import time
from pathlib import Path

from tqdm.asyncio import tqdm

from . import markup, validate
from .llm import Client, LLMError
from .scenarios import ADVERSARIAL, LENGTHS, Scenario, sample, sample_seeded
from .schema import Record

OUT = Path(__file__).resolve().parents[1] / "data" / "awaazbench"

# Train/dev and test come from different model families so test-set style is independent.
MODELS = {
    # Chosen by a 16-record pilot per model (single-attempt acceptance): deepseek 85%, llama-4-scout 63%,
    # mistral-small 56%; qwen3.7-flash (30%) and gpt-5-nano (0%, reasoning exhausted the budget) were dropped.
    "train": ["deepseek/deepseek-v4.1-flash", "meta-llama/llama-4-scout", "mistralai/mistral-small-3.2-24b-instruct"],
    "dev": ["deepseek/deepseek-v4.1-flash", "meta-llama/llama-4-scout", "mistralai/mistral-small-3.2-24b-instruct"],
    "test": ["google/gemini-3.1-flash-lite", "anthropic/claude-haiku-5.5"],
    "adversarial": ["google/gemini-3.1-flash-lite", "anthropic/claude-haiku-5.5"],
}

SYSTEM = """You write realistic but entirely fictional harassment reports from Pakistan. They are used to
train and test a privacy model that protects survivors, so realism and exact labelling both matter.

Return a JSON object with exactly two keys: "narrative" and "summary".

NARRATIVE rules
- Write the report the way a real person would type it into a reporting app, in the requested language,
  register and length. Vary sentence structure; do not start with "I want to report".
- Wrap EVERY identifying detail in a tag of the form [[LABEL|text]], where text is exactly what appears in
  the narrative. Labels:
  PERSON (any named person, including first names and nicknames), ORG (named company, school, university,
  hospital, shop), LOCATION (named area, sector, market, mall, landmark, station below city level),
  ADDRESS (house/street/flat level), PHONE, CNIC, EMAIL, HANDLE (social media username), VEHICLE (number
  plate), ID_NUMBER (employee id, roll number, FIR or account number), DATE (a specific calendar date),
  QUASI_ID (an indirect identifier that would let colleagues or neighbours work out who she is, such as
  "the only female engineer on the third floor" or "the HR head's niece").
- Tag every mention, including repeats. Never tag city, province or country names, generic roles
  ("my manager"), or relative times ("last Tuesday").
- Use every identifier value you are given. Keep PHONE, CNIC, EMAIL, HANDLE, VEHICLE and ID_NUMBER values
  exactly as given. Do not invent extra identifiers beyond those given unless they are QUASI_ID.

SUMMARY rules
- An English public summary of 60-140 words, third person, that keeps what happened, the type of
  harassment, roughly when, and the city, so that activists can act on it.
- It must contain NO identifying detail: no names, organisations, areas, landmarks, addresses, numbers,
  handles, dates or quasi-identifiers. Generalise instead ("a senior colleague at a private company in
  Lahore", "a rickshaw driver", "earlier this month").
- No tags in the summary."""

LANG_TEXT = {
    "en": "English, as a Pakistani person would write it (South Asian English is fine).",
    "roman_ur": "Roman Urdu (Urdu typed in Latin letters) as people in Pakistan actually type it: inconsistent "
        "spellings (mujhe/mjhe/mujhy, nahi/nai/nhi, hai/he/h, kya/kia), a few English words for things like office, "
        "manager, message, screenshot.",
    "ur": "Urdu script. Write names and places in Urdu script inside their tags. Keep phone numbers, CNIC, emails, "
        "handles, plates and ID numbers in Latin characters exactly as given.",
    "mixed": "code-mixed English and Roman Urdu, switching inside sentences the way young urban Pakistanis type.",
}

URGENCY_TEXT = {
    "past": "It happened in the past and is over; she wants it on record and acted on.",
    "ongoing": "It is still happening or keeps recurring; she fears it will continue.",
    "immediate": "She is in danger right now or expects to be within hours (e.g. he is outside, he is on his way).",
}


ANNOTATE = """You are a careful annotator for a privacy dataset. You receive a harassment report in which
identifying details are wrapped in [[LABEL|text]] tags. Some identifying details may have been missed.

Return a JSON object {"tagged": "..."} containing the full report where you:
1. keep every existing tag exactly as it is;
2. add a tag around every identifying detail that is still untagged, using these labels:
   PERSON, ORG, LOCATION (named place below city level), ADDRESS, PHONE, CNIC, EMAIL, HANDLE, VEHICLE,
   ID_NUMBER, DATE (specific calendar date), and QUASI_ID: an indirect identifier that would let people
   who know her work out who she is (a unique role, a rare personal description, an identifying
   combination such as "the only female engineer on the third floor" or "the girl with the green dupatta
   who works at the boutique");
3. change NOTHING else: every character outside the tags must stay identical, including spelling
   mistakes, spacing and punctuation.
Never tag city, province or country names, generic roles ("my manager"), or relative times."""


async def annotate(client: Client, model: str, text: str, spans: list) -> tuple[list, str | None]:
    """Second pass that adds missed tags. Only additions that leave the text unchanged are kept."""
    try:
        out = await client.json(model, ANNOTATE, markup.render(text, spans), temperature=0.0, max_tokens=2500)
        new_text, new_spans = markup.parse(str(out.get("tagged", "")))
    except (LLMError, markup.MarkupError) as e:
        return spans, f"annotate failed: {str(e)[:80]}"
    if new_text != text:
        return spans, "annotate changed text"
    added = [s for s in new_spans if validate._outside(spans, s.start, s.end)]
    return sorted(spans + added, key=lambda s: s.start), None


SYSTEM_SEEDED = SYSTEM + """

REWRITE MODE
- You are given a REAL anonymous harassment report. Rewrite it as if the person had included identifying
  details: insert every given identifier where it fits naturally (a named harasser instead of "a man", a
  named market instead of "the market", his phone number, and so on).
- Keep the events, their order and the tone of the original. Add at most one or two short sentences, only
  where needed to fit an identifier in. Keep the original's spelling mistakes if writing in English.
- Then write it in the requested language, translating if needed. Set it in the given city."""


def prompt_seeded(sc: Scenario) -> str:
    lines = [
        f"Original report:\n\"\"\"\n{sc.seed_text}\n\"\"\"",
        f"Language: {LANG_TEXT[sc.lang]}",
        f"City: {sc.city}",
    ]
    if sc.entities:
        lines.append("Identifiers to insert (label: value):")
        lines += [f"  - {label}: {value}" for label, value in sc.entities]
    else:
        lines.append("Identifiers to insert: none; keep it anonymous (QUASI_ID tags only if one appears).")
    if sc.quasi_id:
        lines.append("Also add one quasi-identifier about the survivor, tagged QUASI_ID.")
    return "\n".join(lines)


def prompt(sc: Scenario) -> str:
    if sc.seed_text:
        return prompt_seeded(sc)
    lines = [
        f"Harassment type: {sc.harassment_type}",
        f"Urgency: {URGENCY_TEXT[sc.urgency]}",
        f"Language: {LANG_TEXT[sc.lang]}",
        f"Register: {sc.register}",
        f"Written by: {sc.narrator}",
        f"The harasser is: {sc.harasser_role}",
        f"City: {sc.city}",
        f"Length: {LENGTHS[sc.length]}",
    ]
    if sc.entities:
        lines.append("Identifiers to use (label: value):")
        lines += [f"  - {label}: {value}" for label, value in sc.entities]
    else:
        lines.append("Identifiers to use: none. Use only generic descriptions; the narrative must have no tags "
                     "except possibly QUASI_ID.")
    if sc.quasi_id:
        lines.append("Also include one or two quasi-identifiers, tagged QUASI_ID.")
    if sc.adversarial:
        lines.append(f"Special requirement: {ADVERSARIAL[sc.adversarial]}")
    return "\n".join(lines)


async def make_one(client: Client, sc: Scenario, models: list[str], attempts: int, rejects: list) -> Record | None:
    for attempt in range(attempts):
        # rotate generator models across attempts: a rate-limited or failing model does not block a record
        model = models[(sc.index + attempt) % len(models)]
        reason = None
        try:
            system = SYSTEM_SEEDED if sc.seed_text else SYSTEM
            out = await client.json(model, system, prompt(sc), temperature=0.9 + 0.05 * attempt)
            narrative, summary = str(out.get("narrative", "")), str(out.get("summary", "")).strip()
            text, spans = markup.parse(narrative)
            spans = validate.drop_city_tags(spans)
            reason = (validate.check_script(text, sc.lang)
                      or validate.check_duplicated(text, spans)
                      or validate.check_required(spans, sc.entities))
            ann_note, n_before = None, len(spans)
            if reason is None:
                spans, ann_note = await annotate(client, model, text, spans)
                n_added = len(spans) - n_before
                spans = validate.propagate(text, validate.drop_city_tags(spans))
                reason = (validate.check_untagged(text, spans)
                          or validate.check_summary(summary, spans, sc.entities))
        except markup.MarkupError as e:
            reason = f"markup: {e}"
        except LLMError as e:
            reason = f"llm: {str(e)[:120]}"
        if reason is None:
            seeded = sc.seed_text is not None
            return Record(
                id=record_id(sc), split=sc.split, source="safecity_seeded" if seeded else "synthetic",
                lang=validate.detect_lang(text), text=text, spans=spans,
                # a seeded record keeps the story's real type only when the annotations gave one
                harassment_type=sc.seed_type if seeded else sc.harassment_type, urgency=sc.urgency,
                summary=summary,
                meta={"model": model, "attempt": attempt, "requested_lang": sc.lang, "annotate": ann_note or "ok",
                      "seed_id": sc.seed_id,
                      "spans_added_by_annotator": n_added, "register": sc.register, "narrator": sc.narrator,
                      "harasser_role": sc.harasser_role, "city": sc.city, "length": sc.length,
                      "given_entities": sc.entities, "quasi_id": sc.quasi_id, "adversarial": sc.adversarial},
            )
        rejects.append({"id": record_id(sc), "model": model, "attempt": attempt, "reason": reason,
                        "lang": sc.lang, "raw": (locals().get("narrative") or "")[:1500]})
    return None


def record_id(sc: Scenario) -> str:
    return f"{'seeded-' if sc.seed_text else ''}{sc.split}-{sc.index:05d}"


SEEDS = OUT / "real" / "safecity.jsonl"


def load_seeds(split: str) -> list[dict]:
    """SafeCity stories of the same published split, in a fixed shuffled order (min 15 words)."""
    if not SEEDS.exists():
        raise SystemExit("run `python -m awaazbench.real` first")
    rows = [json.loads(line) for line in SEEDS.open(encoding="utf8")]
    rows = [r for r in rows if r["split"] == split and len(r["text"].split()) >= 15]
    random.Random(f"seeds-{split}").shuffle(rows)
    return rows


def done_indices(path: Path) -> set[int]:
    if not path.exists():
        return set()
    return {int(json.loads(line)["id"].rsplit("-", 1)[1]) for line in path.open(encoding="utf8") if line.strip()}


async def run(split: str, n: int, start: int, concurrency: int, attempts: int, models: list[str],
              out_dir: Path = OUT, source: str = "synthetic") -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = "seeded_" if source == "safecity" else ""
    out_path, rej_path = out_dir / f"{prefix}{split}.jsonl", out_dir / f"{prefix}{split}.rejects.jsonl"
    done = done_indices(out_path)
    if source == "safecity":
        seeds = load_seeds(split)
        n = min(n, len(seeds) - start)
        scenario = lambda i: sample_seeded(split, i, seeds[i])  # noqa: E731
    else:
        scenario = lambda i: sample(split, i)  # noqa: E731
    todo = [i for i in range(start, start + n) if i not in done]
    print(f"{split}: {len(done)} already done, generating {len(todo)}")
    # Limit records in flight, not just calls: each record makes several sequential calls, and a
    # call-level limit alone lets every record's first call starve the follow-up calls.
    client = Client(concurrency=concurrency)
    in_flight = asyncio.Semaphore(concurrency)
    rejects: list[dict] = []
    accepted = 0
    t0 = time.time()

    async def one(i: int) -> Record | None:
        async with in_flight:
            return await make_one(client, scenario(i), models, attempts, rejects)

    try:
        with out_path.open("a", encoding="utf8") as out, rej_path.open("a", encoding="utf8") as rej:
            tasks = [one(i) for i in todo]
            for fut in tqdm.as_completed(tasks, total=len(tasks)):
                rec = await fut
                if rec is not None:
                    out.write(json.dumps(rec.to_dict(), ensure_ascii=False) + "\n")
                    out.flush()
                    accepted += 1
                while rejects:
                    rej.write(json.dumps(rejects.pop(), ensure_ascii=False) + "\n")
    finally:
        await client.close()
    u = client.usage
    reasons = collections.Counter()
    for line in rej_path.open(encoding="utf8"):
        reasons[json.loads(line)["reason"].split(":")[0]] += 1
    print(f"accepted {accepted}/{len(todo)} in {time.time() - t0:.0f}s; calls {u.calls}, "
          f"cost ${u.cost:.3f} {({k: round(v, 3) for k, v in u.by_model.items()})}")
    print("rejection reasons so far:", dict(reasons.most_common()))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--split", required=True, choices=list(MODELS))
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--concurrency", type=int, default=16)
    p.add_argument("--attempts", type=int, default=3)
    p.add_argument("--models", nargs="*", help="override the split's generator models")
    p.add_argument("--out", type=Path, default=OUT, help="output folder")
    p.add_argument("--source", choices=["synthetic", "safecity"], default="synthetic",
                   help="safecity: rewrite real SafeCity stories of the same split with injected identifiers")
    a = p.parse_args()
    asyncio.run(run(a.split, a.n, a.start, a.concurrency, a.attempts, a.models or MODELS[a.split], a.out, a.source))


if __name__ == "__main__":
    main()
