"""One safeguards row per submitted report, and links between reports that look like the same event.

Linking never blocks, hides or merges anything: every report keeps its own complaint, deadline and reference. The link only
stops repeats from being read as independent corroboration, by the press and by the misuse check.
"""

from datetime import datetime, timedelta
from typing import Any

from rapidfuzz import fuzz, utils
from sqlalchemy import Integer, String, Text, select, update
from sqlalchemy.orm import Mapped, mapped_column

from app import audit
from app.config import get_settings
from app.crypto import decrypt_json, encrypt_json
from app.db import Base, DispatchLog, SessionLocal, SessionRow, TZDateTime, utcnow
from app.embeddings import cosine, embed_with_fallback

AREA_MATCH = 80  # rapidfuzz 0-100: "Lahore" matches "Gulberg, Lahore"


class AbuseCase(Base):
    __tablename__ = "abuse_cases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_ref: Mapped[str] = mapped_column(String, unique=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True)
    device_key: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    group_ref: Mapped[str] = mapped_column(String, index=True)  # reference of the first report in the group (often its own)
    # Encrypted: area, country, narrative embedding, interview length. Cleared after ABUSE_RETENTION_DAYS.
    fingerprint_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    # What the misuse model said, and what a person decided about it.
    assessment: Mapped[str] = mapped_column(String, default="pending")  # pending|clear|flagged|unavailable
    assessed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    signs: Mapped[str] = mapped_column(String, default="")  # comma separated
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    facts_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_state: Mapped[str] = mapped_column(String, default="none", index=True)  # none|open|held|cleared


def same_area(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if not a.get("area") or not b.get("area") or a.get("country") != b.get("country"):
        return False
    return fuzz.token_set_ratio(a["area"], b["area"], processor=utils.default_process) >= AREA_MATCH


def similar_story(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    """The similarity if both accounts tell nearly the same story, else None."""
    if not a.get("vec") or not b.get("vec") or a.get("provider") != b.get("provider"):
        return None
    s = get_settings()
    if a["provider"].startswith("hash"):
        threshold = s.duplicate_threshold_hash
    elif a["provider"].startswith("local"):
        threshold = s.duplicate_threshold_local
    else:
        threshold = s.duplicate_threshold
    score = cosine(a["vec"], b["vec"])
    return score if score >= threshold else None


def fingerprint(row: AbuseCase) -> dict[str, Any]:
    return decrypt_json(row.fingerprint_enc, {}) or {}


async def register(public_ref: str, session_id: str, record: dict[str, Any], *, messages: int = 0) -> AbuseCase:
    """Remember a submitted report and link it to an earlier one about the same event, if there is one."""
    story = (record.get("incident_summary") or "").strip()
    provider, vec = None, None
    if story:
        provider, [vec] = await embed_with_fallback([story], kind="duplicate")
    async with SessionLocal() as db:
        sess = await db.get(SessionRow, session_id)
        fp = {
            "area": record.get("city_area"),
            "country": (record.get("country") or "").upper(),
            "provider": provider,
            "vec": vec,
            "messages": messages,
            "seconds": int((utcnow() - sess.created_at).total_seconds()) if sess else None,
        }
        row = AbuseCase(public_ref=public_ref, group_ref=public_ref, device_key=sess.device_key if sess else None, fingerprint_enc=encrypt_json(fp))
        db.add(row)
        await db.commit()
        # Saved before looking back: of two simultaneous repeats, the later row always sees the earlier one.
        since = row.created_at - timedelta(hours=get_settings().duplicate_window_h)
        earlier = (await db.scalars(select(AbuseCase).where(AbuseCase.id < row.id, AbuseCase.created_at >= since))).all()
        best: tuple[float, AbuseCase] | None = None
        for other in earlier:
            ofp = fingerprint(other)
            score = similar_story(fp, ofp) if same_area(fp, ofp) else None
            if score is not None and (best is None or score > best[0]):
                best = (score, other)
        if best:
            row.group_ref = best[1].group_ref
            audit.add(db, "abuse.linked", public_ref, data={"group": row.group_ref, "similar_to": best[1].public_ref, "similarity": round(best[0], 3)})
            await db.commit()
    return row


async def group_of(public_ref: str) -> list[str]:
    """Every report in the same group, oldest first, including this one."""
    async with SessionLocal() as db:
        group = await db.scalar(select(AbuseCase.group_ref).where(AbuseCase.public_ref == public_ref))
        if group is None:
            return [public_ref]
        return list((await db.scalars(select(AbuseCase.public_ref).where(AbuseCase.group_ref == group).order_by(AbuseCase.id))).all())


async def press_note(public_ref: str) -> str | None:
    """Told to news desks when a linked report already reached them, so two emails are not read as two events."""
    others = [r for r in await group_of(public_ref) if r != public_ref]
    if not others:
        return None
    async with SessionLocal() as db:
        sent = set(
            await db.scalars(
                select(DispatchLog.public_ref).where(
                    DispatchLog.public_ref.in_(others), DispatchLog.kind == "news_email", DispatchLog.status.in_(("sent", "dry_run"))
                )
            )
        )
    refs = [r for r in others if r in sent]
    if not refs:
        return None
    return f"Note: this report may describe the same event as {', '.join(refs)}, sent earlier. Please do not count them as separate confirmations."


def with_note(body: str, note: str | None) -> str:
    if not note or note in body:
        return body
    marker = "--- Case description ---"
    return body.replace(marker, f"{note}\n\n{marker}", 1) if marker in body else f"{note}\n\n{body}"


async def forget_old() -> None:
    """Drop the device link and the narrative fingerprint once they are too old to say anything about misuse."""
    before = utcnow() - timedelta(days=get_settings().abuse_retention_days)
    async with SessionLocal() as db:
        await db.execute(update(AbuseCase).where(AbuseCase.created_at < before, AbuseCase.fingerprint_enc.is_not(None)).values(device_key=None, fingerprint_enc=None))
        await db.execute(update(SessionRow).where(SessionRow.created_at < before, SessionRow.device_key.is_not(None)).values(device_key=None))
        await db.commit()
