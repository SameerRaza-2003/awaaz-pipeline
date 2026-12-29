"""Convert the downloaded real-world datasets into AwaazBench records.

    uv run python -m awaazbench.real

Outputs in data/awaazbench/real/:
- safecity.jsonl: real harassment stories (SafeCity train/dev/test kept as published), with
  harassment_type mapped from the Liu et al. location/harasser annotations where possible.
- urdu_ner.jsonl: Urdu-script sentences from the IJCNLP-08, Jahangir, UNER and MK-PUCIT corpora with
  PERSON / ORG / LOCATION spans (meta.orig_labels keeps the source tag set). These corpora tag cities and
  countries as locations, which AwaazBench deliberately does not, so trainers use LOCATION from them
  only as "ignore" (see ml/train).
"""

import csv
import json
import random
import re
from collections import Counter
from pathlib import Path

from .schema import Record, Span

ROOT = Path(__file__).resolve().parents[1] / "data"
RAW = ROOT / "raw"
OUT = ROOT / "awaazbench" / "real"

# Liu et al. (2019) integer codes -> AwaazBench harassment types.
HARASSER_TO_TYPE = {"1": "domestic", "2": "campus", "3": "campus", "6": "transport", "7": "transport",
                    "8": "workplace"}
LOCATION_TO_TYPE = {"1": "street/public", "2": "transport", "3": "transport", "4": "domestic",
                    "5": "street/public", "6": "street/public", "7": "street/public", "8": "street/public",
                    "9": "street/public", "10": "street/public", "11": "campus", "12": "street/public"}
SAFECITY_FORMS = ("Commenting", "Ogling/Facial Expressions/Staring", "Touching /Groping")


def map_type(ann: dict) -> str | None:
    """Harasser role wins over place (a teacher in the street is still campus harassment)."""
    for code in (ann.get("harasser_type") or "").split(";"):
        if code in HARASSER_TO_TYPE:
            return HARASSER_TO_TYPE[code]
    for code in (ann.get("location_type") or "").split(";"):
        if code in LOCATION_TO_TYPE:
            return LOCATION_TO_TYPE[code]
    return None


def safecity() -> list[Record]:
    out: list[Record] = []
    split_name = {"train": "train", "dev": "dev", "test": "test"}
    for split in ("train", "dev", "test"):
        rows = list(csv.DictReader((RAW / "safecity" / f"{split}.csv").open(encoding="utf8")))
        ann = json.loads((RAW / "harassment_analysis" / f"{split}.json").read_text(encoding="utf8"))
        for i, row in enumerate(rows, start=1):
            text = row["Description"].strip()
            a = ann.get(str(i), {})
            elements = []
            for label, recs in (a.get("records") or {}).items():
                for r in recs:
                    s, e = r["offset"]
                    elements.append({"label": label.lower(), "start": s, "end": e, "text": text[s:e]})
            out.append(Record(
                id=f"safecity-{split}-{i:05d}", split=split_name[split], source="safecity_real", lang="en",
                text=text, spans=[], harassment_type=map_type(a), urgency=None,
                meta={"forms": {f.split("/")[0].strip().lower(): int(row[f]) for f in SAFECITY_FORMS},
                      "harasser_type": a.get("harasser_type"), "location_type": a.get("location_type"),
                      "time_of_day": a.get("time_of_day"), "key_elements": elements},
            ))
    return out


TAG_MAP = {"PERSON": "PERSON", "Person": "PERSON", "ORGANIZATION": "ORG", "Organization": "ORG",
           "LOCATION": "LOCATION", "Location": "LOCATION"}
SENT_END = {"۔", ".", "؟", "?", "!"}


def _tokens_to_record(tokens: list[tuple[str, str]], rid: str, corpus: str) -> Record | None:
    text_parts: list[str] = []
    spans: list[Span] = []
    pos = 0
    cur: tuple[int, int, str] | None = None
    orig = Counter()
    for tok, tag in tokens:
        if text_parts:
            text_parts.append(" ")
            pos += 1
        start = pos
        text_parts.append(tok)
        pos += len(tok)
        label = TAG_MAP.get(tag)
        orig[tag] += 1
        if label and cur and cur[2] == label:
            cur = (cur[0], pos, label)
        else:
            if cur:
                spans.append(Span(cur[0], cur[1], cur[2], ""))
            cur = (start, pos, label) if label else None
    if cur:
        spans.append(Span(cur[0], cur[1], cur[2], ""))
    text = "".join(text_parts)
    for s in spans:
        s.text = text[s.start:s.end]
    if len(tokens) < 4:
        return None
    return Record(id=rid, split="aux", source="urdu_ner", lang="ur", text=text, spans=spans,
                  meta={"corpus": corpus, "orig_labels": dict(orig)})


def _read_tsv(path: Path, sentence_by_blank: bool) -> list[list[tuple[str, str]]]:
    sents: list[list[tuple[str, str]]] = []
    cur: list[tuple[str, str]] = []
    with path.open(encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n\r")
            if not line.strip():
                if sentence_by_blank and cur:
                    sents.append(cur)
                    cur = []
                continue
            if "\t" not in line:
                continue
            tok, tag = line.rsplit("\t", 1)
            tok = tok.strip()
            if not tok:
                continue
            cur.append((tok, tag.strip()))
            if (not sentence_by_blank and tok in SENT_END) or len(cur) >= 120:
                sents.append(cur)
                cur = []
    if cur:
        sents.append(cur)
    return sents


def _read_uner(path: Path) -> list[list[tuple[str, str]]]:
    sents = []
    for line in path.read_text(encoding="utf-16").splitlines():
        toks: list[tuple[str, str]] = []
        for m in re.finditer(r"<([A-Z]+)>(.*?)</\1>|(\S+)", line):
            if m.group(3):
                toks.append((m.group(3), "O"))
            else:
                toks += [(t, m.group(1)) for t in m.group(2).split()]
        if toks:
            sents.append(toks)
    return sents


def urdu_ner(mk_pucit_sample: int = 12000, seed: int = 7) -> list[Record]:
    rng = random.Random(seed)
    corpora = {
        "ijcnlp08": _read_tsv(RAW / "urdu_ner" / "ijnlp.txt", sentence_by_blank=True),
        "jahangir": _read_tsv(RAW / "urdu_ner" / "jahangir.txt", sentence_by_blank=True),
        "uner": _read_uner(RAW / "urdu_ner" / "ner" / "uner.txt"),
    }
    mk = _read_tsv(RAW / "urdu_ner" / "ner" / "mk-pucit.txt", sentence_by_blank=False)
    with_names = [s for s in mk if any(t in ("Person", "Organization") for _, t in s)]
    corpora["mk_pucit"] = rng.sample(with_names, min(mk_pucit_sample, len(with_names)))
    out: list[Record] = []
    for corpus, sents in corpora.items():
        for i, toks in enumerate(sents):
            rec = _tokens_to_record(toks, f"urdu_ner-{corpus}-{i:06d}", corpus)
            if rec:
                out.append(rec)
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, recs in (("safecity", safecity()), ("urdu_ner", urdu_ner())):
        with (OUT / f"{name}.jsonl").open("w", encoding="utf8") as f:
            for r in recs:
                f.write(json.dumps(r.to_dict(), ensure_ascii=False) + "\n")
        by = Counter((r.split, r.harassment_type) if name == "safecity" else r.meta["corpus"] for r in recs)
        print(f"{name}: {len(recs)} records; {dict(sorted(by.items(), key=str))}")


if __name__ == "__main__":
    main()
