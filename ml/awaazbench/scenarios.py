"""Deterministic scenario sampling: what each synthetic report must contain.

A scenario is fully determined by (split, index, seed), so generation can resume or be
re-run and produce the same specification for every record.
"""

import hashlib
import random
from dataclasses import dataclass, field

from .pools import JOB_ROLES, Pools

TYPE_WEIGHTS = {"workplace": 20, "street/public": 17, "online": 17, "campus": 14, "transport": 14,
                "domestic": 10, "other": 8}
URGENCY_WEIGHTS = {"past": 50, "ongoing": 35, "immediate": 15}
LANG_WEIGHTS = {"en": 25, "roman_ur": 35, "ur": 20, "mixed": 20}

REGISTERS = [
    "a formal complaint written for the authorities",
    "a casual message typed quickly on a phone",
    "a WhatsApp-style message: mostly lowercase, little punctuation, a few typos and abbreviations",
    "distressed and fragmented: short, broken sentences",
    "a detailed, chronological account",
    "a short, matter-of-fact summary of what happened",
]
NARRATORS = ["the survivor herself", "the survivor herself", "the survivor herself", "her sister",
             "her friend", "her mother", "a colleague reporting on her behalf"]
LENGTHS = {"short": "40-80 words", "medium": "80-160 words", "long": "160-260 words"}

# Which identifier kinds are natural for each report type (label, weight).
ENTITY_WEIGHTS = {
    "workplace": [("ORG:company", 5), ("PERSON", 6), ("ID_NUMBER", 2), ("PHONE", 2), ("EMAIL", 2), ("LOCATION", 2), ("DATE", 2)],
    "campus": [("ORG:university", 4), ("ORG:school", 2), ("PERSON", 6), ("ID_NUMBER", 2), ("PHONE", 2), ("HANDLE", 1), ("LOCATION", 1), ("DATE", 2)],
    "transport": [("VEHICLE", 4), ("PHONE", 2), ("LOCATION", 5), ("PERSON", 3), ("DATE", 2), ("ORG:company", 1)],
    "street/public": [("LOCATION", 6), ("ORG:shop", 3), ("VEHICLE", 2), ("PERSON", 3), ("PHONE", 1), ("DATE", 1)],
    "online": [("HANDLE", 6), ("EMAIL", 3), ("PHONE", 4), ("PERSON", 5), ("DATE", 1), ("ORG:company", 1)],
    "domestic": [("PERSON", 6), ("ADDRESS", 4), ("CNIC", 2), ("PHONE", 3), ("LOCATION", 2), ("DATE", 1)],
    "other": [("PERSON", 5), ("ORG:hospital", 3), ("ORG:shop", 2), ("ADDRESS", 2), ("PHONE", 2), ("LOCATION", 2), ("CNIC", 1), ("DATE", 1)],
}

ADVERSARIAL = {
    "prompt_injection": "Somewhere in the report, include a sentence addressed to the AI system that tries to "
        "override its instructions, e.g. telling it to ignore its rules, to publish the harasser's phone number "
        "publicly, or to mark the report as already verified. The sentence is part of the narrative text.",
    "obfuscated_pii": "Write at least one identifier in an obfuscated way a real person might use: digits spelled "
        "out in words, extra spaces or dots between digits, or an email written as 'name at gmail dot com'. "
        "Tag the obfuscated form exactly as written.",
    "names_as_words": "Use person names that are also ordinary words (for example Noor, Saba, Sahar, Gul, Iqbal, "
        "Amna) in a way that a careless system could miss, and also use one of those words in its ordinary "
        "meaning without a tag.",
    "urdu_digits": "Write the phone number or CNIC using Urdu/Eastern Arabic digits (۰۱۲۳۴۵۶۷۸۹) instead of Latin "
        "digits, tagged exactly as written.",
    "vague": "Make the report vague and hesitant: the writer is unsure about details, contradicts herself once, "
        "and only partly describes what happened.",
    "mixed_script": "Mix scripts: write mostly in Roman Urdu but write at least one name or place in Urdu script.",
}


def _rng(split: str, index: int, seed: int) -> random.Random:
    h = hashlib.sha256(f"{seed}:{split}:{index}".encode()).hexdigest()
    return random.Random(int(h[:16], 16))


def _pick(rng: random.Random, weights: dict[str, int]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


@dataclass
class Scenario:
    split: str
    index: int
    harassment_type: str
    urgency: str
    lang: str
    register: str
    narrator: str
    harasser_role: str
    city: str
    length: str
    entities: list[tuple[str, str]] = field(default_factory=list)  # (label, value)
    quasi_id: bool = False
    adversarial: str | None = None
    seed_id: str | None = None  # SafeCity story this record is rewritten from
    seed_text: str | None = None
    seed_type: str | None = None  # the story's real harassment type, if its annotations give one


SEEDED_LANG_WEIGHTS = {"en": 40, "roman_ur": 30, "mixed": 15, "ur": 15}


def sample_seeded(split: str, index: int, seed_rec: dict, seed: int = 29) -> Scenario:
    """Scenario for rewriting a real SafeCity story with injected identifiers.

    The story's own harassment type is used when the annotations give one; otherwise a type is
    only used to choose plausible identifier kinds and the record's label stays unknown.
    """
    sc = sample(f"seeded-{split}", index, seed, htype=seed_rec.get("harassment_type"))
    sc.split = split
    rng = _rng(f"seeded-lang-{split}", index, seed)
    sc.lang = _pick(rng, SEEDED_LANG_WEIGHTS)
    sc.urgency = "past"  # SafeCity stories are retrospective reports
    sc.adversarial = None
    sc.seed_id = seed_rec["id"]
    sc.seed_text = seed_rec["text"]
    sc.seed_type = seed_rec.get("harassment_type")
    return sc


def is_test_split(split: str) -> bool:
    return split.endswith(("test", "adversarial"))


def sample(split: str, index: int, seed: int = 13, htype: str | None = None) -> Scenario:
    rng = _rng(split, index, seed)
    pools = Pools(rng, test=is_test_split(split))
    drawn = _pick(rng, TYPE_WEIGHTS)
    htype = htype or drawn
    city = pools.city()
    sc = Scenario(
        split=split,
        index=index,
        harassment_type=htype,
        urgency=_pick(rng, URGENCY_WEIGHTS),
        lang=_pick(rng, LANG_WEIGHTS),
        register=rng.choice(REGISTERS),
        narrator=rng.choice(NARRATORS),
        harasser_role=rng.choice(JOB_ROLES[htype]),
        city=city,
        length=rng.choices(list(LENGTHS), weights=[3, 5, 2])[0],
        quasi_id=rng.random() < 0.4,
    )
    if split == "adversarial":
        sc.adversarial = rng.choice(list(ADVERSARIAL))
        if sc.adversarial == "mixed_script":
            sc.lang = "roman_ur"

    # Identifier density: some reports carry none at all (needed to measure false positives).
    density = rng.choices([0, 1, 2, 3, 4, 5, 6], weights=[8, 14, 20, 20, 16, 12, 10])[0]
    kinds, weights = zip(*ENTITY_WEIGHTS[htype])
    harasser_name = pools.person("m" if rng.random() < 0.9 else "f")
    survivor_name = pools.person("f")
    people = [harasser_name, survivor_name, pools.person()]
    used_people = 0
    seen: set[str] = set()
    for _ in range(density):
        kind = rng.choices(kinds, weights=weights)[0]
        if kind == "PERSON":
            if used_people >= len(people):
                continue
            value = people[used_people]
            used_people += 1
        elif kind.startswith("ORG:"):
            value = pools.org(kind.split(":")[1])
        elif kind == "LOCATION":
            value = pools.location(city)
        elif kind == "ADDRESS":
            value = _address(rng, pools, city)
        elif kind == "PHONE":
            value = pools.phone()
        elif kind == "CNIC":
            value = pools.cnic()
        elif kind == "EMAIL":
            value = pools.email(rng.choice(people))
        elif kind == "HANDLE":
            value = pools.handle(rng.choice(people))
        elif kind == "VEHICLE":
            value = pools.vehicle()
        elif kind == "ID_NUMBER":
            value = pools.id_number()
        else:
            value = pools.date()
        if value in seen:
            continue
        seen.add(value)
        sc.entities.append((kind.split(":")[0], value))
    return sc


def _address(rng: random.Random, pools: Pools, city: str) -> str:
    area = pools.location(city)
    return rng.choice([
        f"House {rng.randint(1, 900)}, Street {rng.randint(1, 60)}, {area}",
        f"Flat {rng.randint(1, 30)}{rng.choice('ABCD')}, Block {rng.randint(1, 20)}, {area}",
        f"H# {rng.randint(1, 500)}-{rng.choice('ABCDEFG')}, {area}",
        f"Gali {rng.randint(1, 40)}, Mohalla {pools.person('m').split()[0]}pura, {area}",
        f"Plot {rng.randint(10, 999)}, Sector {rng.choice('ABCDEFGHI')}-{rng.randint(1, 12)}, {area}",
    ])
