"""Train and evaluate the identifier tagger (token classification over subwords, BIO tags).

    uv run python -m awaazbench.tagger --model xlm-roberta-base --run xlmr-base
    uv run python -m awaazbench.tagger --model xlm-roberta-base --run xlmr-base-synth-only --sources synthetic
    uv run python -m awaazbench.tagger --model xlm-roberta-base --run xlmr-base-1k --train-size 1000

Training data sources (--sources): synthetic (train.jsonl), seeded (seeded_train.jsonl), urdu_ner (real
Urdu news NER; IJCNLP-08, UNER and MK-PUCIT. The Jahangir corpus is held out as a real-text test). The
Urdu NER corpora tag cities and countries as LOCATION, which AwaazBench does not, so tokens inside their
LOCATION spans get label -100 (ignored by the loss) instead of being taught as either class.

Evaluation: dev picks the best epoch; the frozen test splits are only scored once, at the end.
"""

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset
from transformers import (AutoModelForTokenClassification, AutoTokenizer, DataCollatorForTokenClassification,
                          Trainer, TrainerCallback, TrainingArguments)

from .metrics import S, by_group, evaluate
from .schema import SPAN_LABELS

ML = Path(__file__).resolve().parents[1]
DATA = ML / "data" / "awaazbench"
MODELS = ML / "models"
RESULTS = ML / "results" / "tagger"

LABELS = ["O"] + [f"{p}-{lab}" for lab in SPAN_LABELS for p in ("B", "I")]
L2I = {lab: i for i, lab in enumerate(LABELS)}
IGNORE = -100
MAX_LEN = 512
STRIDE = 128


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf8")] if path.exists() else []


def load_sources(sources: list[str], split: str) -> list[dict]:
    recs: list[dict] = []
    if "synthetic" in sources:
        recs += read(DATA / f"{split}.jsonl")
    if "seeded" in sources:
        recs += read(DATA / f"seeded_{split}.jsonl")
    if "urdu_ner" in sources and split == "train":
        recs += [r for r in read(DATA / "real" / "urdu_ner.jsonl") if r["meta"]["corpus"] != "jahangir"]
    return recs


class Windows(Dataset):
    """Subword windows with BIO labels aligned from character spans."""

    def __init__(self, recs: list[dict], tok, with_labels: bool = True):
        self.items: list[dict] = []
        self.owners: list[tuple[int, list[tuple[int, int]]]] = []  # (record index, offsets) for decoding
        for ri, rec in enumerate(recs):
            enc = tok(rec["text"], truncation=True, max_length=MAX_LEN, stride=STRIDE,
                      return_overflowing_tokens=True, return_offsets_mapping=True)
            for w in range(len(enc["input_ids"])):
                offsets = enc["offset_mapping"][w]
                item = {"input_ids": enc["input_ids"][w], "attention_mask": enc["attention_mask"][w]}
                if with_labels:
                    item["labels"] = self._labels(rec, offsets)
                self.items.append(item)
                self.owners.append((ri, offsets))

    @staticmethod
    def _labels(rec: dict, offsets) -> list[int]:
        ignore_loc = rec.get("source") == "urdu_ner"
        spans = sorted(rec["spans"], key=lambda s: s["start"])
        labels = []
        for a, b in offsets:
            if a == b:  # special tokens
                labels.append(IGNORE)
                continue
            lab = L2I["O"]
            for s in spans:
                if a < s["end"] and b > s["start"]:
                    if ignore_loc and s["label"] == "LOCATION":
                        lab = IGNORE
                    else:
                        lab = L2I[("B-" if a <= s["start"] else "I-") + s["label"]]
                    break
            labels.append(lab)
        return labels

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int) -> dict:
        return self.items[i]


def decode(recs: list[dict], ds: Windows, logits: list[np.ndarray], o_threshold: float | None = None) -> list[list[S]]:
    """Merge window predictions (argmax per token, first window wins overlaps) into char spans.

    o_threshold: a token is "O" only if P(O) >= o_threshold; otherwise it takes its best identifier label.
    None is plain argmax. Values above 0.5 trade precision for recall (scripts/tune_tagger_threshold.py)."""
    per_rec: list[dict[int, tuple[int, int, str]]] = [dict() for _ in recs]
    o = LABELS.index("O")
    for (ri, offsets), lg in zip(ds.owners, logits):
        pred = lg.argmax(-1)
        if o_threshold is not None:
            prob = np.exp(lg - lg.max(-1, keepdims=True))
            prob /= prob.sum(-1, keepdims=True)
            alt = np.where(np.arange(lg.shape[-1]) == o, -np.inf, lg).argmax(-1)
            pred = np.where(prob[:, o] >= o_threshold, o, alt)
        text = recs[ri]["text"]
        for (a, b), p in zip(offsets, pred[: len(offsets)]):
            while a < b and text[a].isspace():  # some tokenizers (DeBERTa, BERT-style) include the leading space
                a += 1
            if a == b or a in per_rec[ri]:
                continue
            per_rec[ri][a] = (a, b, LABELS[int(p)])
    out: list[list[S]] = []
    for ri, toks in enumerate(per_rec):
        spans: list[S] = []
        cur: list | None = None
        text = recs[ri]["text"]
        for a in sorted(toks):
            _, b, lab = toks[a]
            if lab == "O":
                if cur:
                    spans.append(S(*cur))
                cur = None
                continue
            tag, kind = lab.split("-", 1)
            gap = text[cur[1]:a] if cur else ""
            if cur and kind == cur[2] and (tag == "I" or gap == "") and len(gap) <= 1:
                cur[1] = b
            else:
                if cur:
                    spans.append(S(*cur))
                cur = [a, b, kind]
        if cur:
            spans.append(S(*cur))
        out.append(spans)
    return out


def gold(rec: dict) -> list[S]:
    return [S(s["start"], s["end"], s["label"]) for s in rec["spans"]]


def predict(trainer: Trainer, recs: list[dict], tok) -> tuple[list[list[S]], float]:
    ds = Windows(recs, tok, with_labels=False)
    t0 = time.time()
    out = trainer.predict(ds)
    secs = time.time() - t0
    logits = [out.predictions[i][: len(ds.items[i]["input_ids"])] for i in range(len(ds))]
    return decode(recs, ds, logits), 1000 * secs / max(1, len(recs))


def score(recs: list[dict], preds: list[list[S]], labels: tuple[str, ...] | None = None) -> dict:
    items = [(r["text"], gold(r), [p for p in ps if labels is None or p.label in labels])
             for r, ps in zip(recs, preds)]
    return {"overall": evaluate(items, labels),
            "by_lang": by_group(items, [r["lang"] for r in recs]),
            "by_source": by_group(items, [r["source"] for r in recs])}


class Tagger:
    """Inference wrapper used by the ML server: texts -> character spans."""

    def __init__(self, path: str | Path, device: str | None = None, postprocess: bool = True,
                 o_threshold: float | None = None):
        path = Path(path)
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.tok = AutoTokenizer.from_pretrained(str(path))
        self.model = AutoModelForTokenClassification.from_pretrained(str(path)).to(self.device).eval()
        self.postprocess = postprocess  # word snapping + fragment/generic filtering (see postprocess.py)
        # decision.json is written by scripts/tune_tagger_threshold.py (threshold chosen on dev)
        cfg = path / "decision.json"
        if o_threshold is None and cfg.exists():
            o_threshold = json.loads(cfg.read_text())["o_threshold"]
        self.o_threshold = o_threshold

    @torch.no_grad()
    def logits(self, texts: list[str]) -> tuple[list[dict], Windows, list[np.ndarray]]:
        recs = [{"text": t, "spans": []} for t in texts]
        ds = Windows(recs, self.tok, with_labels=False)
        out = []
        for item in ds.items:
            ids = torch.tensor([item["input_ids"]], device=self.device)
            mask = torch.tensor([item["attention_mask"]], device=self.device)
            out.append(self.model(input_ids=ids, attention_mask=mask).logits[0].float().cpu().numpy())
        return recs, ds, out

    def __call__(self, texts: list[str]) -> list[list[dict]]:
        recs, ds, logits = self.logits(texts)
        decoded = decode(recs, ds, logits, self.o_threshold)
        if self.postprocess:
            from .postprocess import clean
            decoded = [clean(t, spans) for t, spans in zip(texts, decoded)]
        return [[{"start": s.start, "end": s.end, "label": s.label, "text": t[s.start:s.end]} for s in spans]
                for t, spans in zip(texts, decoded)]


class DevEval(TrainerCallback):
    """Score the dev split with the real span metrics after each epoch (for model selection)."""

    def __init__(self, recs, tok, log):
        self.recs, self.tok, self.log = recs, tok, log
        self.trainer: Trainer | None = None

    def on_epoch_end(self, args, state, control, **kw):
        preds, _ = predict(self.trainer, self.recs, self.tok)
        m = evaluate([(r["text"], gold(r), p) for r, p in zip(self.recs, preds)])
        self.log.append({"epoch": round(state.epoch), "dev_strict_f1": m["strict"]["f1"],
                         "dev_privacy_recall": m["privacy"]["recall"], "dev_privacy_f2": m["privacy"]["f2"]})
        print("dev", self.log[-1])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="xlm-roberta-base")
    p.add_argument("--run", required=True)
    p.add_argument("--sources", nargs="+", default=["synthetic", "seeded", "urdu_ner"])
    p.add_argument("--train-size", type=int, default=0, help="subsample AwaazBench train records (0 = all)")
    p.add_argument("--train-langs", nargs="*", help="only train on these languages (cross-lingual ablation)")
    p.add_argument("--epochs", type=float, default=5)
    p.add_argument("--lr", type=float, default=3e-5)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--save", action="store_true", help="keep the trained weights in ml/models/")
    p.add_argument("--fp32", action="store_true", help="full precision (DeBERTa-v3 diverges to NaN in bf16)")
    a = p.parse_args()

    random.seed(a.seed)
    torch.manual_seed(a.seed)
    tok = AutoTokenizer.from_pretrained(a.model)

    train = load_sources(a.sources, "train")
    bench = [r for r in train if r["source"] != "urdu_ner"]
    aux = [r for r in train if r["source"] == "urdu_ner"]
    if a.train_langs:
        bench = [r for r in bench if r["lang"] in a.train_langs]
    if a.train_size:
        bench = random.Random(a.seed).sample(bench, min(a.train_size, len(bench)))
    train = bench + aux
    dev = read(DATA / "dev.jsonl") + read(DATA / "seeded_dev.jsonl")
    print(f"train {len(bench)} AwaazBench + {len(aux)} Urdu NER records; dev {len(dev)}")

    model = AutoModelForTokenClassification.from_pretrained(
        a.model, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id=L2I)
    out_dir = MODELS / f"tagger-{a.run}"
    args = TrainingArguments(
        output_dir=str(out_dir), num_train_epochs=a.epochs, learning_rate=a.lr,
        per_device_train_batch_size=a.batch, per_device_eval_batch_size=32, warmup_steps=0.1,  # ratio
        weight_decay=0.01, bf16=torch.cuda.is_available() and not a.fp32, save_strategy="epoch", save_total_limit=1,
        logging_steps=100, report_to=[], seed=a.seed, dataloader_num_workers=0,
    )
    log: list[dict] = []
    cb = DevEval(dev, tok, log)
    trainer = Trainer(model=model, args=args, train_dataset=Windows(train, tok),
                      data_collator=DataCollatorForTokenClassification(tok), callbacks=[cb])
    cb.trainer = trainer
    t0 = time.time()
    trainer.train()
    train_secs = time.time() - t0

    results = {"run": a.run, "model": a.model, "args": vars(a), "n_train_bench": len(bench),
               "n_train_aux": len(aux), "train_seconds": round(train_secs), "dev_curve": log, "test": {}}
    for name, recs, labels in (
        ("test", read(DATA / "test.jsonl") + read(DATA / "seeded_test.jsonl"), None),
        ("adversarial", read(DATA / "adversarial.jsonl"), None),
        ("urdu_news_real", [r for r in read(DATA / "real" / "urdu_ner.jsonl") if r["meta"]["corpus"] == "jahangir"],
         ("PERSON", "ORG")),
    ):
        if not recs:
            continue
        if labels:  # score only the labels this corpus annotates consistently with AwaazBench
            recs = [dict(r, spans=[s for s in r["spans"] if s["label"] in labels]) for r in recs]
        preds, ms = predict(trainer, recs, tok)
        results["test"][name] = {"ms_per_doc_gpu": round(ms, 2), **score(recs, preds, labels)}
        o = results["test"][name]["overall"]
        print(f"{name}: strict F1 {o['strict']['f1']:.3f} privacy recall {o['privacy']['recall']:.3f} "
              f"leak {o['privacy']['leak_rate']:.3f} char-P {o['privacy']['char_precision']:.3f}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{a.run}.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    if a.save:
        trainer.save_model(str(out_dir / "final"))
        tok.save_pretrained(str(out_dir / "final"))
    else:
        import shutil
        shutil.rmtree(out_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
