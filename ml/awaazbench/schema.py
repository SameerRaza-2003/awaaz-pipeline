"""Labels and the record format shared by every AwaazBench split."""

from dataclasses import asdict, dataclass, field
from typing import Any

# Identifier spans. City, province and country names are deliberately NOT tagged: the
# Awaaz public summary is allowed to name the city (see GENERIC_PLACE_WORDS in
# backend/app/tools/pii.py), so tagging them would contradict the product's policy.
SPAN_LABELS = (
    "PERSON",  # a named individual (survivor, harasser, witness)
    "ORG",  # named company, school, university, hospital, shop, office
    "LOCATION",  # named place below city level: area, sector, market, mall, landmark, station
    "ADDRESS",  # house / street / flat level address
    "PHONE",
    "CNIC",
    "EMAIL",
    "HANDLE",  # social media username or profile name
    "VEHICLE",  # number plate
    "ID_NUMBER",  # employee id, roll number, case / FIR number, account number
    "DATE",  # a specific calendar date
    "QUASI_ID",  # indirect identifier: unique role, rare description, identifying combination
)

# Same classes as backend/app/agents/schemas.py HARASSMENT_TYPES.
HARASSMENT_TYPES = ("workplace", "street/public", "online", "campus", "transport", "domestic", "other")

# past: happened and is over; ongoing: still happening or recurring; immediate: in danger now.
URGENCY = ("past", "ongoing", "immediate")

LANGS = ("en", "roman_ur", "ur", "mixed")

SPLITS = ("train", "dev", "test", "adversarial")


@dataclass
class Span:
    start: int
    end: int  # exclusive
    label: str
    text: str


@dataclass
class Record:
    id: str
    split: str
    source: str  # synthetic | safecity_seeded | safecity_real | urdu_ner
    lang: str
    text: str
    spans: list[Span] = field(default_factory=list)
    harassment_type: str | None = None
    urgency: str | None = None
    summary: str | None = None  # gold anonymised English public summary
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Record":
        d = dict(d)
        d["spans"] = [Span(**s) for s in d.get("spans", [])]
        return cls(**d)
