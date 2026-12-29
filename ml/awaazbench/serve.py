"""Local ML server for the Awaaz backend. Case text never leaves this machine.

    uv run uvicorn awaazbench.serve:app --port 8100

Each model loads only if its path is set (env var or ml/serve.json), so the server can run any subset:
  AWAAZ_TAGGER      ml/models/tagger-<run>/final            -> POST /tag
  AWAAZ_CLASSIFIER  ml/models/classifier-<run>              -> POST /classify
  AWAAZ_EMBEDDER    ml/models/<run> (sentence-transformers)  -> POST /embed (kind query | passage: matching)
  AWAAZ_DUP_EMBEDDER ml/models/<run> (sentence-transformers) -> POST /embed (kind duplicate: same-event linking)
  AWAAZ_RERANKER    ml/models/<run> (cross-encoder)          -> POST /rerank
  AWAAZ_REWRITER    ml/models/rewriter-<run>/adapter         -> POST /rewrite
The backend treats every endpoint as optional and falls back to its deterministic path on any error.
"""

import json
import math
import os
from contextlib import asynccontextmanager
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

ML = Path(__file__).resolve().parents[1]
CONFIG = ML / "serve.json"
KEYS = ("tagger", "classifier", "embedder", "dup_embedder", "reranker", "rewriter")


def configured() -> dict[str, Path]:
    cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    out = {}
    for k in KEYS:
        v = os.environ.get(f"AWAAZ_{k.upper()}") or cfg.get(k)
        if v:
            p = Path(v)
            out[k] = p if p.is_absolute() else ML / p
    return out


class Models:
    def __init__(self):
        self.paths = configured()
        self.loaded: dict[str, object] = {}
        self.lock = threading.Lock()  # one GPU, serialise model calls

    def get(self, key: str):
        if key not in self.paths:
            raise HTTPException(404, f"{key} is not configured")
        with self.lock:
            if key not in self.loaded:
                self.loaded[key] = self._load(key, self.paths[key])
        return self.loaded[key]

    @staticmethod
    def _load(key: str, path: Path):
        if key == "tagger":
            from .tagger import Tagger
            return Tagger(path)
        if key == "classifier":
            from .classifier import Classifier
            return Classifier(path)
        if key in ("embedder", "dup_embedder"):
            from sentence_transformers import SentenceTransformer
            return SentenceTransformer(str(path))
        if key == "reranker":
            from sentence_transformers.cross_encoder import CrossEncoder
            return CrossEncoder(str(path))
        from .rewriter import LocalGen
        return LocalGen(adapter=path)


models = Models()


@asynccontextmanager
async def lifespan(_app):
    # Load every configured model before serving: lazily, the first rewrite took ~26 s, past the backend's
    # ML_TIMEOUT_S, so the first request after a restart fell back. AWAAZ_PRELOAD=0 keeps lazy loading.
    if os.environ.get("AWAAZ_PRELOAD", "1") != "0":
        for key in models.paths:
            models.get(key)
    yield


app = FastAPI(title="Awaaz local ML server", lifespan=lifespan)


class Texts(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=256)


class EmbedIn(Texts):
    # query | passage: matching encoder (e5-style models use prefixes); duplicate: the duplicate encoder. One
    # encoder cannot do both: trained jointly, duplicate ROC-AUC fell from 0.983 to 0.919 (results/matching/).
    kind: str = "query"


class RerankIn(BaseModel):
    query: str
    docs: list[str] = Field(min_length=1, max_length=100)


class RewriteIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


def timed(fn):
    t0 = time.perf_counter()
    out = fn()
    return out, round(1000 * (time.perf_counter() - t0), 2)


@app.get("/health")
def health() -> dict:
    return {"configured": sorted(models.paths), "loaded": sorted(models.loaded)}


@app.post("/tag")
def tag(body: Texts) -> dict:
    m = models.get("tagger")
    with models.lock:
        spans, ms = timed(lambda: m(body.texts))
    return {"spans": spans, "ms": ms}


@app.post("/classify")
def classify(body: Texts) -> dict:
    m = models.get("classifier")
    with models.lock:
        out, ms = timed(lambda: m(body.texts))
    return {"results": out, "ms": ms}


@app.post("/embed")
def embed(body: EmbedIn) -> dict:
    key = "dup_embedder" if body.kind == "duplicate" else "embedder"
    m = models.get(key)
    texts = body.texts
    if "e5" in str(models.paths[key]).lower():
        texts = [("passage: " if body.kind == "passage" else "query: ") + t for t in texts]
    with models.lock:
        vecs, ms = timed(lambda: m.encode(texts, normalize_embeddings=True).tolist())
    return {"vectors": vecs, "model": f"local:{models.paths[key].name}", "ms": ms}


@app.post("/rerank")
def rerank(body: RerankIn) -> dict:
    m = models.get("reranker")
    import torch
    pairs = [(body.query, d) for d in body.docs]
    with models.lock:  # raw logits -> probabilities, the scale the dev threshold was tuned on (matching.py)
        logits, ms = timed(lambda: m.predict(pairs, activation_fn=torch.nn.Identity(), convert_to_numpy=True))
    return {"scores": [round(1 / (1 + math.exp(-float(x))), 6) for x in logits], "ms": ms}


@app.post("/rewrite")
def rewrite(body: RewriteIn) -> dict:
    m = models.get("rewriter")
    with models.lock:
        [text], ms = timed(lambda: m([body.text], batch=1))
    return {"description": text, "ms": ms}
