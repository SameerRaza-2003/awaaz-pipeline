from sqlalchemy import select

from app import ml_client
from app.config import get_settings
from app.db import Community, SessionLocal
from app.embeddings import cosine, embed_with_fallback, pack, unpack


async def ensure_community_embeddings(provider_name: str | None = None) -> str:
    """(Re)compute cached community embeddings when missing or produced by another provider."""
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Community).where(Community.active.is_(True)))).all()
        stale = [(r.id, f"{r.name}. {r.description}") for r in rows
                 if unpack(r.embedding_json)[0] != provider_name or provider_name is None]
    if not stale:
        return provider_name or ""
    # The embedding call can take seconds: no database transaction is held open across it.
    name, vecs = await embed_with_fallback([text for _, text in stale], kind="passage")
    async with SessionLocal() as db:
        for (cid, _), v in zip(stale, vecs, strict=True):
            row = await db.get(Community, cid)
            if row is not None:
                row.embedding_json = pack(name, v)
        await db.commit()
    return name


async def score_communities(public_text: str, country: str) -> list[dict]:
    """Cosine similarity of the case against every active community in the country (or GLOBAL)."""
    name, [case_vec] = await embed_with_fallback([public_text])
    await ensure_community_embeddings(name)
    country = country.upper()
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Community).where(Community.active.is_(True)))).all()
    out = []
    for r in rows:
        countries = {c.strip().upper() for c in r.countries.split(",")}
        if country not in countries and "GLOBAL" not in countries:
            continue
        prov, vec = unpack(r.embedding_json)
        score = cosine(case_vec, vec) if vec and prov == name else 0.0
        out.append(
            {
                "community_id": r.id,
                "name": r.name,
                "email": r.email,
                "description": r.description,
                "countries": r.countries,
                "score": round(score, 4),
                "provider": name,
            }
        )
    out.sort(key=lambda x: x["score"], reverse=True)
    if get_settings().matching_rerank and out:
        out = await rerank(public_text, out)
    return out


RERANK_TOP = 10


async def rerank(public_text: str, scored: list[dict]) -> list[dict]:
    """Rescore the top communities with the local cross-encoder; keep the embedding order if it is unavailable."""
    top = scored[:RERANK_TOP]
    scores = await ml_client.rerank(public_text, [f"{x['name']}. {x['description']}" for x in top])
    if scores is None:
        return scored
    for x, s in zip(top, scores, strict=True):
        x["embedding_score"] = x["score"]
        x["score"] = round(s, 4)  # the ML server returns probabilities (sigmoid of the cross-encoder logit)
        x["provider"] = f"{x['provider']}+rerank"
    rest = [dict(x, score=0.0) for x in scored[RERANK_TOP:]]
    return sorted(top, key=lambda x: x["score"], reverse=True) + rest


def effective_threshold(scores: list[dict]) -> float:
    s = get_settings()
    provider = str(scores[0].get("provider", "")) if scores else ""
    if provider.endswith("+rerank"):
        return s.match_threshold_rerank
    if provider.startswith("local"):
        return s.match_threshold_local
    return s.match_threshold_hash if provider.startswith("hash") else s.match_threshold


def select_recipients(scores: list[dict], threshold: float | None = None, top_k: int | None = None) -> list[dict]:
    s = get_settings()
    if threshold is None:
        threshold = effective_threshold(scores)
    top_k = s.match_top_k if top_k is None else top_k
    ranked = sorted(scores, key=lambda x: x["score"], reverse=True)
    passing = [x for x in ranked if x["score"] >= threshold]
    if passing and s.match_margin > 0:
        # Embedding scores are compressed; also require being close to the best match.
        best = passing[0]["score"]
        passing = [x for x in passing if best - x["score"] <= s.match_margin]
    return passing[:top_k]
