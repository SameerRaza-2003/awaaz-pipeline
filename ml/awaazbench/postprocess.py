"""Span post-processing for the tagger's raw output (evaluated as its own ablation).

Raw subword decoding produces three kinds of error that cost precision without protecting anyone:
1. spans that start or end inside a word ("logistic|s company"): snap to whole words;
2. fragments with no content ("s", "was", "-related"): drop;
3. ORG / LOCATION / PERSON spans made only of generic words or job roles ("private steel company",
   "the director"): drop. A named organisation always carries a distinctive token ("Kohsar Logistics"); a
   generalised one, as the public summary is supposed to write, does not.
4. contact-type spans made only of words for the kind of contact ("phone number", "social media account"),
   with no digit, "@" or Urdu script: drop.
"""

import re

from .metrics import S
from .pools import JOB_ROLES
from .validate import GENERIC, HONORIFICS

WORD = re.compile(r"[\w؀-ۿ@.'-]+")
STOP = set("""a an the of and or to in on at for with by from is was were be been her his she he they it this that as are
her their our my your its who which whom whose where when while than then also only very more most some any each other
another such into onto over under about after before during near behind opposite specific particular certain several
private public government local small large big new old main senior junior female male woman women man men girl boy
""".split())
NAMED = {"ORG", "LOCATION", "PERSON"}
# kinds of organisation and place that are descriptions, not names
KINDS = set("""agency estate real firm factory mill plant manufacturing organisation organization ngo department
institute institution academy centre center clinic hospital pharmacy shop store mall plaza shopping market bazaar
restaurant hotel hostel office bank branch school college university campus madrasa mosque station stop terminal
park road street area colony society sector town city village neighbourhood neighborhood building apartment flat
house home residence property company companies business enterprise industry industries services service
corporation group team unit firm call textile textiles steel garments logistics software technology tech it
marketing media news channel transport bus van rickshaw taxi ride-hailing app platform""".split())
# job roles and relations: "the director" describes a person, it does not name one
ROLES = {w.lower() for roles in JOB_ROLES.values() for r in roles for w in r.split()} | set("""assistant manager
boss colleague teacher student intern cashier clerk officer employee staff member owner landlord tenant husband wife
cousin uncle aunt brother sister father mother relative friend neighbour neighbor driver guard doctor nurse lawyer
accountant engineer analyst receptionist trainer coach principal lecturer""".split())
GEN = GENERIC | KINDS | ROLES
# contact-type labels on words that only name the kind of contact ("phone number", "social media account")
CONTACT = {"PHONE", "EMAIL", "HANDLE", "CNIC", "ID_NUMBER", "VEHICLE"}
CONTACT_WORDS = set("""phone number numbers mobile cell contact contacts handle handles account accounts social media
id email e-mail mail address whatsapp instagram facebook tiktok snapchat twitter x profile page username user name
card cnic national identity plate registration vehicle car bike motorbike sim""".split())


def _snap(text: str, s: S) -> S:
    start, end = s.start, s.end
    while start > 0 and re.match(r"[\w؀-ۿ]", text[start - 1]) and re.match(r"[\w؀-ۿ]", text[start]):
        start -= 1
    while end < len(text) and re.match(r"[\w؀-ۿ]", text[end]) and end > 0 and re.match(r"[\w؀-ۿ]", text[end - 1]):
        end += 1
    return S(start, end, s.label)


def _tokens(t: str) -> list[str]:
    return [w.lower().strip(".'-") for w in WORD.findall(t)]


def clean(text: str, spans: list[S]) -> list[S]:
    out: list[S] = []
    for s in sorted(spans, key=lambda x: x.start):
        s = _snap(text, s)
        toks = [w for w in _tokens(text[s.start:s.end]) if w]
        content = [w for w in toks if w not in STOP]
        if not content or len(text[s.start:s.end].strip()) < 2:
            continue  # fragment
        # A digits-required rule for PHONE/ID spans was tried and removed: it cut the false holds on
        # summaries (26.9% -> 24.0%) but lost real identifiers (test privacy recall 0.922 -> 0.904).
        if s.label in CONTACT and not re.search(r"[\d@؀-ۿ]", text[s.start:s.end]):
            if all(w in CONTACT_WORDS or w in STOP for w in toks):
                continue  # names the kind of contact, not a value
        if s.label in NAMED and not re.search(r"[؀-ۿ]", text[s.start:s.end]):
            if all(w in GEN or w in STOP or w in HONORIFICS for w in toks):
                continue  # generic description, not a name
        if out and out[-1].label == s.label and s.start <= out[-1].end + 1:
            out[-1] = S(out[-1].start, max(out[-1].end, s.end), s.label)  # merge touching pieces
        elif out and s.start < out[-1].end:
            continue  # overlap after snapping: keep the first
        else:
            out.append(s)
    return out
