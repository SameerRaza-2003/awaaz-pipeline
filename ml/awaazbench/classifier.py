"""Report-understanding classifier: harassment type (7 classes) and urgency (3 levels) from one encoder.

    uv run python -m awaazbench.classifier --model xlm-roberta-base --run cls-xlmr-base
    uv run python -m awaazbench.classifier --run cls-type-only --tasks type          # single-task ablation
    uv run python -m awaazbench.classifier --run cls-no-real --sources synthetic seeded  # without real data
    uv run python -m awaazbench.classifier --baseline tfidf --run cls-tfidf

Missing labels are masked per head: SafeCity stories have no urgency label, and only some have a
harassment type that can be mapped from their annotations.
"""

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from torch import nn
from transformers import AutoConfig, AutoModel, AutoTokenizer, get_linear_schedule_with_warmup

from .schema import HARASSMENT_TYPES, URGENCY

ML = Path(__file__).resolve().parents[1]
DATA = ML / "data" / "awaazbench"
RESULTS = ML / "results" / "classifier"
MODELS = ML / "models"
TASKS = {"type": HARASSMENT_TYPES, "urgency": URGENCY}
FIELD = {"type": "harassment_type", "urgency": "urgency"}


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf8")] if path.exists() else []


def load(split: str, sources: list[str]) -> list[dict]:
    recs: list[dict] = []
    if "synthetic" in sources:
        recs += read(DATA / f"{split}.jsonl")
    if "seeded" in sources:
        # seeded urgency was assumed ("past"), not observed: never train or score on it
        recs += [dict(r, urgency=None) for r in read(DATA / f"seeded_{split}.jsonl")]
    if "safecity" in sources:
        recs += [r for r in read(DATA / "real" / "safecity.jsonl") if r["split"] == split]
    return recs


def targets(recs: list[dict], task: str) -> np.ndarray:
    classes = TASKS[task]
    return np.array([classes.index(r[FIELD[task]]) if r.get(FIELD[task]) in classes else -100 for r in recs])


class MultiHead(nn.Module):
    def __init__(self, name: str, tasks: list[str], encoder_config=None):
        super().__init__()
        # inference passes the saved encoder config, so no pretrained weights are downloaded just to be overwritten
        self.enc = AutoModel.from_config(encoder_config) if encoder_config is not None else AutoModel.from_pretrained(name)
        hid = self.enc.config.hidden_size
        self.drop = nn.Dropout(0.1)
        # keys are prefixed: "type" would clash with nn.Module attributes inside a ModuleDict
        self.heads = nn.ModuleDict({f"head_{t}": nn.Linear(hid, len(TASKS[t])) for t in tasks})

    def forward(self, input_ids, attention_mask):
        h = self.enc(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        # mean pooling over real tokens
        m = attention_mask.unsqueeze(-1).to(h.dtype)
        pooled = self.drop((h * m).sum(1) / m.sum(1).clamp(min=1))
        return {k.removeprefix("head_"): head(pooled) for k, head in self.heads.items()}


class Classifier:
    """Inference wrapper used by the ML server: texts -> type and urgency with probabilities."""

    def __init__(self, path: str | Path, device: str | None = None):
        path = Path(path)
        cfg = json.loads((path / "config.json").read_text())
        self.tasks, self.max_len = cfg["tasks"], cfg["max_len"]
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.tok = AutoTokenizer.from_pretrained(str(path))
        enc_cfg = AutoConfig.from_pretrained(str(path / "encoder")) if (path / "encoder").exists() else None
        self.model = MultiHead(cfg["base"], self.tasks, enc_cfg)
        self.model.load_state_dict(torch.load(path / "model.pt", map_location="cpu"))
        self.model.to(self.device).eval()

    @torch.no_grad()
    def __call__(self, texts: list[str]) -> list[dict]:
        enc = self.tok(texts, truncation=True, max_length=self.max_len, padding=True, return_tensors="pt").to(self.device)
        logits = self.model(enc["input_ids"], enc["attention_mask"])
        out = [{} for _ in texts]
        for t in self.tasks:
            probs = logits[t].float().softmax(-1).cpu().numpy()
            for i, row in enumerate(probs):
                out[i][FIELD[t]] = TASKS[t][int(row.argmax())]
                out[i][f"{FIELD[t]}_confidence"] = round(float(row.max()), 4)
        return out


def batches(n: int, size: int, shuffle: bool, rng: random.Random):
    idx = list(range(n))
    if shuffle:
        rng.shuffle(idx)
    for i in range(0, n, size):
        yield idx[i : i + size]


@torch.no_grad()
def predict(model, tok, texts: list[str], tasks: list[str], max_len: int, dev) -> tuple[dict, float]:
    model.eval()
    out = {t: [] for t in tasks}
    t0 = time.time()
    for b in batches(len(texts), 64, False, random.Random(0)):
        enc = tok([texts[i] for i in b], truncation=True, max_length=max_len, padding=True, return_tensors="pt").to(dev)
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            logits = model(enc["input_ids"], enc["attention_mask"])
        for t in tasks:
            out[t].append(logits[t].float().argmax(-1).cpu().numpy())
    ms = 1000 * (time.time() - t0) / max(1, len(texts))
    return {t: np.concatenate(v) if v else np.array([]) for t, v in out.items()}, ms


def scores(y: np.ndarray, p: np.ndarray, classes: tuple[str, ...]) -> dict | None:
    keep = y != -100
    if not keep.any():
        return None
    y, p = y[keep], p[keep]
    labels = list(range(len(classes)))
    rep = classification_report(y, p, labels=labels, target_names=list(classes), output_dict=True, zero_division=0)
    return {"n": int(keep.sum()), "accuracy": round(accuracy_score(y, p), 4),
            "macro_f1": round(f1_score(y, p, labels=sorted(set(y)), average="macro", zero_division=0), 4),
            "per_class_f1": {c: round(rep[c]["f1-score"], 4) for c in classes if rep[c]["support"] > 0},
            "per_class_recall": {c: round(rep[c]["recall"], 4) for c in classes if rep[c]["support"] > 0},
            "confusion": confusion_matrix(y, p, labels=labels).tolist()}


def eval_sets() -> dict[str, list[dict]]:
    return {
        "test_synthetic": read(DATA / "test.jsonl"),
        "test_seeded": [dict(r, urgency=None) for r in read(DATA / "seeded_test.jsonl")],
        "test_safecity_real": [r for r in read(DATA / "real" / "safecity.jsonl") if r["split"] == "test"],
        "adversarial": read(DATA / "adversarial.jsonl"),
    }


def fit_tfidf(train: list[dict], task: str):
    """Character n-gram TF-IDF + logistic regression for one task (strong for Roman Urdu spelling)."""
    y = targets(train, task)
    keep = y != -100
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True, max_features=300000)
    x = vec.fit_transform([r["text"] for r, k in zip(train, keep) if k])
    clf = LogisticRegression(max_iter=2000, alpha=0.25, class_weight="balanced").fit(x, y[keep])
    return vec, clf


def run_tfidf(args, train: list[dict]) -> dict:
    """The TF-IDF baseline, one model per task, scored on every eval set."""
    res: dict = {}
    for task in args.tasks:
        vec, clf = fit_tfidf(train, task)
        for name, recs in eval_sets().items():
            if not recs:
                continue
            t0 = time.time()
            p = clf.predict(vec.transform([r["text"] for r in recs]))
            ms = 1000 * (time.time() - t0) / len(recs)
            s = scores(targets(recs, task), p, TASKS[task])
            if s:
                res.setdefault(name, {})[task] = {**s, "ms_per_doc_cpu": round(ms, 3)}
    return res


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--model", default="xlm-roberta-base")
    p.add_argument("--baseline", choices=["tfidf"])
    p.add_argument("--tasks", nargs="+", default=["type", "urgency"], choices=list(TASKS))
    p.add_argument("--sources", nargs="+", default=["synthetic", "seeded", "safecity"])
    p.add_argument("--train-size", type=int, default=0)
    p.add_argument("--epochs", type=int, default=4)
    p.add_argument("--lr", type=float, default=3e-5)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--max-len", type=int, default=384)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--save", action="store_true")
    a = p.parse_args()
    rng = random.Random(a.seed)
    torch.manual_seed(a.seed)

    train = load("train", a.sources)
    if a.train_size:
        train = rng.sample(train, min(a.train_size, len(train)))
    dev_recs = load("dev", a.sources)
    print(f"train {len(train)}, dev {len(dev_recs)}; label counts:",
          {t: int((targets(train, t) != -100).sum()) for t in a.tasks})
    result = {"run": a.run, "args": vars(a), "n_train": len(train)}

    if a.baseline == "tfidf":
        result["test"] = run_tfidf(a, train)
    else:
        dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        tok = AutoTokenizer.from_pretrained(a.model)
        model = MultiHead(a.model, a.tasks).to(dev)
        texts = [r["text"] for r in train]
        ys = {t: torch.tensor(targets(train, t)) for t in a.tasks}
        # class weights counter the imbalance (SafeCity is mostly street/transport)
        weights = {}
        for t in a.tasks:
            counts = np.bincount(ys[t][ys[t] != -100].numpy(), minlength=len(TASKS[t])).astype(float)
            weights[t] = torch.tensor((counts.sum() / np.maximum(counts, 1) / len(counts)) ** 0.5,
                                      dtype=torch.float, device=dev)
        steps = a.epochs * ((len(train) + a.batch - 1) // a.batch)
        opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01)
        sched = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
        best, best_state, curve = -1.0, None, []
        t0 = time.time()
        for epoch in range(a.epochs):
            model.train()
            for b in batches(len(train), a.batch, True, rng):
                enc = tok([texts[i] for i in b], truncation=True, max_length=a.max_len, padding=True,
                          return_tensors="pt").to(dev)
                with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                    logits = model(enc["input_ids"], enc["attention_mask"])
                loss = 0.0
                for t in a.tasks:
                    y = ys[t][b].to(dev)
                    if (y != -100).any():
                        loss = loss + nn.functional.cross_entropy(logits[t].float(), y, weight=weights[t],
                                                                  ignore_index=-100)
                if isinstance(loss, float):
                    continue
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                sched.step()
                opt.zero_grad()
            preds, _ = predict(model, tok, [r["text"] for r in dev_recs], a.tasks, a.max_len, dev)
            dev_scores = {t: scores(targets(dev_recs, t), preds[t], TASKS[t]) for t in a.tasks}
            sel = float(np.mean([s["macro_f1"] for s in dev_scores.values() if s]))
            curve.append({"epoch": epoch + 1, **{f"dev_{t}_macro_f1": s["macro_f1"] for t, s in dev_scores.items() if s}})
            print(curve[-1])
            if sel > best:
                best = sel
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        result["train_seconds"] = round(time.time() - t0)
        result["dev_curve"] = curve
        model.load_state_dict(best_state)
        result["test"] = {}
        for name, recs in eval_sets().items():
            if not recs:
                continue
            preds, ms = predict(model, tok, [r["text"] for r in recs], a.tasks, a.max_len, dev)
            for t in a.tasks:
                s = scores(targets(recs, t), preds[t], TASKS[t])
                if s:
                    result["test"].setdefault(name, {})[t] = {**s, "ms_per_doc_gpu": round(ms, 3)}
        # CPU latency on a small sample, for the deterministic-vs-AI latency comparison
        cpu = torch.device("cpu")
        model.to(cpu)
        sample_texts = [r["text"] for r in (eval_sets()["test_synthetic"] or train)[:100]]
        _, ms_cpu = predict(model, tok, sample_texts, a.tasks, a.max_len, cpu)
        result["ms_per_doc_cpu"] = round(ms_cpu, 2)
        if a.save:
            out = MODELS / f"classifier-{a.run}"
            out.mkdir(parents=True, exist_ok=True)
            torch.save(model.state_dict(), out / "model.pt")
            model.enc.config.save_pretrained(str(out / "encoder"))
            tok.save_pretrained(str(out))
            (out / "config.json").write_text(json.dumps({"base": a.model, "tasks": a.tasks, "max_len": a.max_len}))

    for name, per_task in result.get("test", {}).items():
        print(name, {t: (s["accuracy"], s["macro_f1"]) for t, s in per_task.items()})
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{a.run}.json").write_text(json.dumps(result, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
