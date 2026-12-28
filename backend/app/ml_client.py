"""Client for the local ML server (ml/awaazbench/serve.py).

Every call is optional: it returns None when the server is not configured, unreachable, slow or returns
an error, and callers then keep their deterministic or hosted path. Case text sent here stays on this
machine.
"""

import logging
from typing import Any

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

# Tagger labels -> scanner entity kinds (backend/app/tools/pii.py). DATE is allowed in public text and
# QUASI_ID is a phrase, not a value the scanner can match, so neither becomes a known entity.
KIND = {"PERSON": "person", "ORG": "org", "LOCATION": "place", "ADDRESS": "contact", "PHONE": "contact",
        "EMAIL": "contact", "CNIC": "identifier", "HANDLE": "identifier", "VEHICLE": "identifier",
        "ID_NUMBER": "identifier"}


def enabled() -> bool:
    return bool(get_settings().ml_server_url.strip())


async def _post(path: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    s = get_settings()
    if not enabled():
        return None
    try:
        async with httpx.AsyncClient(timeout=s.ml_timeout_s) as client:
            r = await client.post(s.ml_server_url.rstrip("/") + path, json=payload)
            r.raise_for_status()
            return r.json()
    except Exception as e:  # noqa: BLE001 - any failure means "use the fallback"
        log.warning("ml server %s failed: %s", path, type(e).__name__)
        return None


async def tag(texts: list[str]) -> list[list[dict[str, Any]]] | None:
    texts = [t for t in texts if t and t.strip()]
    if not texts:
        return []
    out = await _post("/tag", {"texts": texts})
    return out["spans"] if out else None


async def identifiers(texts: list[str]) -> list[dict[str, str]] | None:
    """Known entities for the scanner, found by the local tagger."""
    spans = await tag(texts)
    if spans is None:
        return None
    seen: set[tuple[str, str]] = set()
    items = []
    for doc in spans:
        for s in doc:
            kind = KIND.get(s["label"])
            value = s["text"].strip()
            if kind and len(value) >= 2 and (value, kind) not in seen:
                seen.add((value, kind))
                items.append({"value": value, "kind": kind})
    return items


async def classify(text: str) -> dict[str, Any] | None:
    out = await _post("/classify", {"texts": [text]})
    return out["results"][0] if out and out.get("results") else None


async def embed(texts: list[str], kind: str = "query") -> tuple[str, list[list[float]]] | None:
    out = await _post("/embed", {"texts": texts, "kind": kind})
    return (out["model"], out["vectors"]) if out else None


async def rerank(query: str, docs: list[str]) -> list[float] | None:
    out = await _post("/rerank", {"query": query, "docs": docs})
    return out["scores"] if out else None


async def rewrite(text: str) -> str | None:
    out = await _post("/rewrite", {"text": text})
    if not out:
        return None
    return (out.get("description") or "").strip() or None
