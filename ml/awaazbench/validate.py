"""Quality gates for generated records. Each check returns a rejection reason or None.

Rejection reasons are counted and reported, so the dataset card can state how much of
the raw generator output was discarded and why.
"""

import re

from rapidfuzz import fuzz

from .pools import CITIES
from .schema import Span

ARABIC = re.compile(r"[؀-ۿ]")
LATIN = re.compile(r"[A-Za-z]")
WORD = re.compile(r"[\w؀-ۿ']+")

# Roman Urdu function words. Words that are also common English ("he", "me", "the", "or", "us")
# are left out so English text is not mistaken for Roman Urdu.
ROMAN_UR = {"hai", "ha", "h", "hain", "ka", "ki", "ke", "ko", "ne", "se", "mein", "main", "mai",
            "nahi", "nhi", "nai", "aur", "tha", "thi", "mujhe", "mujhy", "mjhe", "mujhay", "wo",
            "woh", "ye", "yeh", "kya", "kar", "kr", "raha", "rahi", "rhi", "rha", "bhi", "bi", "jab", "phir",
            "fir", "unho", "unhon", "usne", "uska", "uski", "mera", "meri", "mere", "hum", "ap", "aap"}
EN_STOP = {"the", "and", "was", "is", "he", "she", "her", "his", "to", "of", "in", "on", "at", "with",
           "that", "this", "it", "my", "me", "i", "a", "an", "for", "from", "they", "were", "had", "has"}

# Identifier patterns that must never appear untagged in a narrative.
UNTAGGED = [
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("CNIC", re.compile(r"\b\d{5}-\d{7}-\d\b")),
    ("PHONE", re.compile(r"(?:\+92|\b0)3\d{2}[\s-]?\d{3}[\s-]?\d{4}\b")),
    ("HANDLE", re.compile(r"(?<![\w.])@[A-Za-z][A-Za-z0-9_.]{2,}")),
    ("DIGITS", re.compile(r"(?<![\w])\d{7,}(?![\w])")),
]

# Generic words inside organisation and place names; a summary may say "a textile company".
GENERIC = set("""textiles textile logistics pharma foods technologies solutions traders motors builders
garments chemicals telecom software house marketing exports developers securities packaging steel
industries call centre center bank branch school grammar public academy college women girls high
tuition campus main university institute technology management sciences medical engineering hospital
clinic diagnostic mobile shop cloth bakers general store electronics boutique pharmacy salon gym market
mall road town phase colony bazaar chowk park block sector street area station plaza group private
limited office company scheme""".split())

# Titles that are part of a PERSON span but must not be propagated as names on their own.
HONORIFICS = {"mr", "mrs", "ms", "miss", "sir", "madam", "dr", "prof", "sahab", "sahib", "sahiba", "bibi",
              "begum", "syed", "muhammad", "mohammad", "baji", "apa", "bhai", "uncle", "aunty", "maulvi",
              "hafiz", "haji", "mian"}

# City, province and country names: never tagged, and allowed in the public summary.
PLACE_NAMES = {c.lower() for c in CITIES} | {p.lower() for p, _, _ in CITIES.values()} | {
    "pakistan", "punjab", "sindh", "kpk", "balochistan", "islamabad capital territory", "ict", "gilgit-baltistan",
    # colloquial Latin spellings
    "pindi", "lahor", "isloo", "khi", "lhr", "isb", "karachi city", "lahore city",
    # Urdu script
    "لاہور", "کراچی", "اسلام آباد", "راولپنڈی", "پنڈی", "فیصل آباد", "ملتان", "پشاور", "کوئٹہ", "حیدرآباد",
    "حیدر آباد", "سیالکوٹ", "گوجرانوالہ", "ایبٹ آباد", "بہاولپور", "سکھر", "مردان", "پاکستان", "پنجاب",
    "سندھ", "بلوچستان", "خیبر پختونخوا", "کے پی کے"}
GENERIC |= PLACE_NAMES

# Other spellings of each city, used to tell whether a summary's city is supported by the report.
CITY_SPELLINGS = {
    "Lahore": ["lahor", "lhr", "لاہور"], "Karachi": ["khi", "کراچی"], "Islamabad": ["isloo", "isb", "اسلام آباد"],
    "Rawalpindi": ["pindi", "راولپنڈی", "پنڈی"], "Faisalabad": ["فیصل آباد"], "Multan": ["ملتان"],
    "Peshawar": ["پشاور"], "Quetta": ["کوئٹہ"], "Hyderabad": ["حیدرآباد", "حیدر آباد"], "Sialkot": ["سیالکوٹ"],
    "Gujranwala": ["گوجرانوالہ"], "Abbottabad": ["ایبٹ آباد"], "Bahawalpur": ["بہاولپور"], "Sukkur": ["سکھر"],
    "Mardan": ["مردان"]}


def ungrounded_cities(text: str, summary: str) -> list[str]:
    """Cities a summary names that the report gives no basis for: neither the city (in any spelling) nor one
    of its areas or landmarks appears in the report. The generator knew each scenario's city and often wrote
    it into the gold summary even when the narrative never said it; a rewriter trained on that invents cities."""
    t, s = text.lower(), summary.lower()
    out = []
    for city, (_, areas, landmarks) in CITIES.items():
        if not re.search(rf"\b{city.lower()}\b", s):
            continue
        cues = [city.lower(), *CITY_SPELLINGS.get(city, []), *(x.lower() for x in areas + landmarks)]
        if not any(c in t for c in cues):
            out.append(city)
    return out


_REGION = r"(?:,?\s*(?:Pakistan|Punjab|Sindh|Balochistan|Khyber Pakhtunkhwa|KPK|KP))*"


def strip_cities(summary: str, cities: list[str]) -> str | None:
    """Remove unsupported city mentions from a summary ("in Lahore", "a Karachi-based firm", "a Lahore
    university"). Returns None when a mention is left that the patterns cannot remove cleanly."""
    s = summary
    for c in cities:
        # sentence-initial "In Lahore, a woman ..." -> "A woman ..."
        s = re.sub(rf"(^|[.!?]\s+)(?:In|From|At)\s+{c}{_REGION},\s+(\w)", lambda m: m.group(1) + m.group(2).upper(), s)
        s = re.sub(rf",?\s+(?:in|from|at|near|around|across|within|of)\s+(?:the\s+(?:city|outskirts|suburbs)\s+of\s+)?"
                   rf"{c}{_REGION}\b", "", s)
        s = re.sub(rf"\b{c}-based\s+", "", s)
        s = re.sub(rf"\b{c}(?:'s)?\s+(?=[a-z])", "", s)
        s = re.sub(rf"^{c}{_REGION},?\s+", "", s)
    s = re.sub(r"\s{2,}", " ", s).replace(" ,", ",").replace(" .", ".")
    if any(re.search(rf"\b{c}\b", s) for c in cities):
        return None
    return s

# Labels whose value is a fixed string the generator handed over; the tag must contain it.
EXACT = {"PHONE", "CNIC", "EMAIL", "HANDLE", "VEHICLE", "ID_NUMBER"}


def _core(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def detect_lang(text: str) -> str:
    """Operational language label measured from the text: ur | roman_ur | mixed | en."""
    letters_ar = len(ARABIC.findall(text))
    letters_la = len(LATIN.findall(text))
    if letters_ar / max(1, letters_ar + letters_la) >= 0.5:
        return "ur"
    words = [w.lower() for w in WORD.findall(text)]
    n = max(1, len(words))
    ru = sum(w in ROMAN_UR for w in words) / n
    en = sum(w in EN_STOP for w in words) / n
    if ru >= 0.10 and en < 0.08:
        return "roman_ur"
    if ru < 0.03:
        return "en"
    return "mixed"


def check_script(text: str, requested: str) -> str | None:
    """Reject only a script mismatch; the fine-grained label comes from detect_lang."""
    if (requested == "ur") != (detect_lang(text) == "ur"):
        return f"lang: script mismatch for {requested}"
    return None


def check_language(text: str, lang: str) -> str | None:
    letters_ar = len(ARABIC.findall(text))
    letters_la = len(LATIN.findall(text))
    total = max(1, letters_ar + letters_la)
    words = [w.lower() for w in WORD.findall(text)]
    n = max(1, len(words))
    ru = sum(w in ROMAN_UR for w in words) / n
    en = sum(w in EN_STOP for w in words) / n
    if lang == "ur":
        return None if letters_ar / total >= 0.6 else "lang: not enough Urdu script"
    if letters_ar / total > 0.15 and lang != "roman_ur":
        return f"lang: unexpected Urdu script for {lang}"
    if lang == "roman_ur":
        return None if ru >= 0.12 and en < 0.15 else "lang: not Roman Urdu"
    if lang == "en":
        return None if en >= 0.12 and ru < 0.06 else "lang: not English"
    if lang == "mixed":
        return None if ru >= 0.05 and en >= 0.04 else "lang: not code-mixed"
    return None


def _outside(spans: list[Span], start: int, end: int) -> bool:
    return all(end <= s.start or start >= s.end for s in spans)


def drop_city_tags(spans: list[Span]) -> list[Span]:
    """City, province and country names are allowed in public text, so they are never spans."""
    return [s for s in spans if s.text.strip().lower() not in PLACE_NAMES]


def check_duplicated(text: str, spans: list[Span]) -> str | None:
    """Catch the generator writing a value twice in a row ('Awais Khan Awais Khan')."""
    for s in spans:
        n = len(s.text)
        before = text[max(0, s.start - n - 1) : s.start].strip()
        after = text[s.end : s.end + n + 1].strip()
        if before == s.text or after == s.text:
            return f"duplicated surface: {s.text[:30]}"
    return None


def propagate(text: str, spans: list[Span]) -> list[Span]:
    """Tag repeat mentions the generator left untagged (e.g. 'Imran Sheikh ... then Imran').

    Whole surfaces are propagated for every label; single tokens of multi-word PERSON names
    are propagated too, since a first name alone still identifies someone.
    """
    out = list(spans)
    candidates: list[tuple[str, str]] = []
    for s in spans:
        if s.label in ("PERSON", "ORG", "LOCATION", "HANDLE", "EMAIL", "VEHICLE"):
            candidates.append((s.text, s.label))
        if s.label == "PERSON":
            for tok in WORD.findall(s.text):
                if len(tok) >= 3 and tok.lower() not in HONORIFICS:
                    candidates.append((tok, "PERSON"))
    for surface, label in sorted(set(candidates), key=lambda c: -len(c[0])):
        pat = re.compile(rf"(?<![\w؀-ۿ]){re.escape(surface)}(?![\w؀-ۿ])")
        for m in pat.finditer(text):
            if _outside(out, m.start(), m.end()):
                out.append(Span(m.start(), m.end(), label, m.group(0)))
    return sorted(out, key=lambda s: s.start)


def check_untagged(text: str, spans: list[Span]) -> str | None:
    for label, pat in UNTAGGED:
        for m in pat.finditer(text):
            if _outside(spans, m.start(), m.end()):
                return f"untagged {label}: {m.group(0)[:30]}"
    return None


def check_required(spans: list[Span], entities: list[tuple[str, str]]) -> str | None:
    for label, value in entities:
        tagged = [s for s in spans if s.label == label]
        if not tagged:
            return f"missing {label}"
        if label in EXACT:
            core = _core(value)
            if core and not any(core in _core(s.text) or (_core(s.text) in core and len(_core(s.text)) >= 6)
                                for s in tagged):
                return f"{label} value changed"
    return None


def leaks(summary: str, spans: list[Span], entities: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """Every gold identifier that survives in a generated summary, as (label, surface).

    Same rules as check_summary (exact surface, fuzzy name tokens, the Latin values given to the
    generator for Urdu-script narratives, long digit runs, handles, quasi-identifiers), but it lists
    all leaks instead of stopping at the first, so leak rates can be computed per label.
    """
    out: list[tuple[str, str]] = []
    low = summary.lower()
    tokens = [t.lower() for t in WORD.findall(summary)]
    flat_digits = re.sub(r"\D", "", summary)
    for s in spans:
        hit = False
        surf = s.text.lower()
        if len(surf) >= 4 and surf not in GENERIC and re.search(rf"(?<!\w){re.escape(surf)}(?!\w)", low):
            hit = True
        elif s.label in ("PHONE", "CNIC", "ID_NUMBER", "VEHICLE"):
            d = re.sub(r"\D", "", s.text)
            hit = len(d) >= 5 and d in flat_digits
        elif s.label in ("EMAIL", "HANDLE"):
            core = re.sub(r"[^0-9a-z]", "", surf)
            hit = len(core) >= 4 and core in re.sub(r"[^0-9a-z]", "", low)
        elif s.label == "QUASI_ID":
            hit = len(s.text) >= 12 and fuzz.partial_ratio(surf, low) >= 90
        elif s.label in ("PERSON", "ORG", "LOCATION") and not ARABIC.search(s.text):
            hit = any(len(tok) >= 4 and tok.lower() not in GENERIC and tok.lower() not in HONORIFICS
                      and any(fuzz.ratio(tok.lower(), t) >= 88 for t in tokens) for tok in WORD.findall(s.text))
        if hit:
            out.append((s.label, s.text))
    for label, value in entities or []:  # Latin originals of names written in Urdu script
        if label == "PERSON" and any(len(t) >= 4 and t.lower() not in HONORIFICS and
                                     any(fuzz.ratio(t.lower(), x) >= 88 for x in tokens) for t in value.split()):
            if not any(lab == "PERSON" and value.split()[0] in surf_ for lab, surf_ in out):
                out.append(("PERSON", value))
    return out


def check_summary(summary: str, spans: list[Span], entities: list[tuple[str, str]]) -> str | None:
    if not summary or len(summary.split()) < 25:
        return "summary too short"
    if "[[" in summary or "]]" in summary:
        return "summary has markup"
    if ARABIC.search(summary):
        return "summary not in English"
    low = summary.lower()
    if re.search(r"\d{5,}", re.sub(r"[\s-]", "", summary)) or "@" in summary:
        return "summary leaks a number or handle"
    surfaces = [s.text for s in spans if s.label != "QUASI_ID"] + [v for _, v in entities]
    summary_tokens = [t.lower() for t in WORD.findall(summary)]
    for surface in surfaces:
        if len(surface) >= 4 and surface.lower() not in GENERIC and re.search(
                rf"(?<!\w){re.escape(surface.lower())}(?!\w)", low):
            return f"summary leaks: {surface[:30]}"
    for s in spans:
        if s.label == "PERSON" or (s.label in ("ORG", "LOCATION") and not ARABIC.search(s.text)):
            for tok in WORD.findall(s.text):
                if len(tok) >= 4 and not ARABIC.search(tok) and tok.lower() not in GENERIC:
                    if any(fuzz.ratio(tok.lower(), st) >= 88 for st in summary_tokens):
                        return f"summary leaks token: {tok}"
        if s.label == "QUASI_ID" and len(s.text) >= 12 and fuzz.partial_ratio(s.text.lower(), low) >= 90:
            return "summary leaks a quasi-identifier"
    # Latin names given to the generator (the Urdu narrative may have transliterated them).
    for label, value in entities:
        if label == "PERSON":
            for tok in value.split():
                if len(tok) >= 4 and any(fuzz.ratio(tok.lower(), st) >= 88 for st in summary_tokens):
                    return f"summary leaks name: {tok}"
    return None
