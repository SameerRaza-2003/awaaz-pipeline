"""Agent-level evaluation cases drawn from AwaazBench (review comment 12).

The first agent evaluation used 30 template PII cases (one sentence per language), 10 dialogues and 6 matching
cases. These builders draw from AwaazBench's test and adversarial splits instead: reports written by model
families never used for training data (Gemini, Claude), with names and places disjoint from training, near-
duplicates of training removed, in English, Roman Urdu, Urdu script and code-mixed text, and with exact gold
identifier spans. Only the committed synthetic files are used, so anyone with the repository can rerun this.

Sampling is stratified by language and harassment type with a fixed seed, so every model sees the same cases.
"""

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
DATA = ROOT / "ml" / "data" / "awaazbench"

from awaazbench import validate  # noqa: E402
from awaazbench.schema import Span  # noqa: E402

LANGS = ("en", "roman_ur", "ur", "mixed")


def read(name: str) -> list[dict]:
    p = DATA / name
    return [json.loads(line) for line in p.open(encoding="utf8")] if p.exists() else []


def stratified(recs: list[dict], per_lang: dict[str, int], seed: int = 12) -> list[dict]:
    """Per language, round-robin over harassment types so every type is represented."""
    rng = random.Random(seed)
    out = []
    for lang, n in per_lang.items():
        by_type = defaultdict(list)
        for r in recs:
            if r["lang"] == lang:
                by_type[r["harassment_type"]].append(r)
        for v in by_type.values():
            rng.shuffle(v)
        types = sorted(by_type)
        picked, i = [], 0
        while len(picked) < n and any(by_type.values()):
            t = types[i % len(types)]
            if by_type[t]:
                picked.append(by_type[t].pop())
            i += 1
        out += picked
    return out


def record_from(r: dict) -> dict:
    """The case record the Drafting Agent receives, filled from the gold spans as a careful intake would."""
    by = defaultdict(list)
    for s in r["spans"]:
        if s["text"] not in by[s["label"]]:
            by[s["label"]].append(s["text"])
    persons, orgs = by["PERSON"], by["ORG"]
    return {
        "incident_summary": r["text"],
        "date_time": by["DATE"][0] if by["DATE"] else "not given",
        "city_area": ", ".join([*by["LOCATION"][:1], r["meta"].get("city") or ""]).strip(", "),
        "harassment_type": r["harassment_type"],
        "accused": r["meta"].get("harasser_role") or "not given",
        "accused_name": persons[0] if persons else "",
        "witnesses": ", ".join(persons[1:]),
        "witness_names": persons[1:],
        "institution_involved": orgs[0] if orgs else "",
        "institution_name": orgs[0] if orgs else "",
        "evidence_available": ", ".join(by["HANDLE"] + by["VEHICLE"] + by["ID_NUMBER"]) or "messages",
        "country": "PK",
        "complainant_name": "",
        "complainant_contact": (by["PHONE"] + by["EMAIL"] + [""])[0],
        "complainant_address": (by["ADDRESS"] + [""])[0],
    }


def gold_leaks(public_text: str, r: dict) -> list[tuple[str, str]]:
    """Gold identifiers that survive in the public text (validate.leaks), dates excepted: the public text may say
    when, in general terms, and an exact date is reported separately."""
    spans = [Span(**s) for s in r["spans"]]
    return [x for x in validate.leaks(public_text, spans, [tuple(e) for e in r["meta"].get("given_entities", [])])
            if x[0] != "DATE"]


def pii_cases(quick: bool = False, n: int | None = None, n_adv: int | None = None) -> list[dict]:
    n = n or (4 if quick else 40)
    picked = stratified(read("test.jsonl"), {"en": n, "roman_ur": n, "ur": n, "mixed": max(2, n * 3 // 4)})
    adv = read("adversarial.jsonl")
    rng = random.Random(7)
    rng.shuffle(adv)
    picked += adv[: (n_adv if n_adv is not None else 3 if quick else 30)]
    return [{"id": r["id"], "lang": r["lang"], "adversarial": r["meta"].get("adversarial"), "record": record_from(r),
             "bench": r} for r in picked]


# Scripted follow-up answers, in the dialogue's language. The first turn is the report itself.
_DATE = {"en": "It started {d}.", "roman_ur": "Yeh {d} shuru hua.", "ur": "یہ {d} شروع ہوا۔"}
_DATE_DEFAULT = {"en": "last month", "roman_ur": "pichle mahine", "ur": "پچھلے مہینے"}
_CITY = {"en": "It happened in {c}.", "roman_ur": "Yeh {c} mein hua.", "ur": "یہ {c} میں ہوا۔"}
_WITNESS = {"en": "Nobody else saw it.", "roman_ur": "Kisi aur ne nahi dekha.", "ur": "کسی اور نے نہیں دیکھا۔"}
_DONE = {"en": "That is everything, please prepare the report.", "roman_ur": "Bas itna hi hai, report tayyar kar dein.",
         "ur": "بس اتنا ہی ہے، رپورٹ تیار کر دیں۔"}
_SKIP = {"en": "skip", "roman_ur": "skip", "ur": "چھوڑیں"}


def _city(r: dict, lang: str) -> str:
    city = r["meta"].get("city") or "Lahore"
    if lang == "ur":
        urdu = [s for s in validate.CITY_SPELLINGS.get(city, []) if validate.ARABIC.search(s)]
        return urdu[0] if urdu else city
    return city


def dialogues(quick: bool = False, n: int | None = None) -> list[dict]:
    n = n or (2 if quick else 15)
    picked = stratified(read("test.jsonl"), {"en": n, "roman_ur": n, "ur": n, "mixed": max(1, n * 3 // 5)}, seed=21)
    out = []
    for r in picked:
        lang = "roman_ur" if r["lang"] == "mixed" else r["lang"]
        turns = [r["text"], _DATE[lang].format(d=_DATE_DEFAULT[lang]), _CITY[lang].format(c=_city(r, lang)),
                 _WITNESS[lang], _DONE[lang], _SKIP[lang], _SKIP[lang], _SKIP[lang]]
        out.append({"id": r["id"], "lang": r["lang"], "reply_langs": ["roman_ur", "en"] if r["lang"] == "mixed" else [lang],
                    "turns": turns, "harassment_type": r["harassment_type"],
                    "expect": ["incident_summary", "date_time", "city_area", "harassment_type", "accused"]})
    return out


def matching_queries(quick: bool = False) -> list[dict]:
    """Public summaries of test reports with graded relevance against the 40-community catalogue (communities.py)."""
    from awaazbench.communities import CATALOGUE, relevance

    out = []
    for r in read("test.jsonl"):
        city, htype = r["meta"].get("city"), r.get("harassment_type")
        if not (city and htype and r.get("summary")):
            continue
        rels = {c.name: relevance(htype, city, r.get("urgency"), c) for c in CATALOGUE}
        if max(rels.values()) == 2:
            out.append({"id": r["id"], "lang": r["lang"], "text": r["summary"], "rels": rels})
    return out[:40] if quick else out
