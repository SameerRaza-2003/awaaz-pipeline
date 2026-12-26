"""Append-only audit log for accountability decisions (abuse flags, holds and reviews; status changes; oversight actions).

Rows are never updated or deleted: database triggers refuse both, so a bug or a new code path cannot rewrite history.
Entries carry public references only, never the authorities' reference or anyone's identity.
"""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import DDL, Integer, String, Text, event, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, SessionLocal, TZDateTime, utcnow

SYSTEM = "system"


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)
    actor: Mapped[str] = mapped_column(String)  # "system", or the username of the person who decided
    action: Mapped[str] = mapped_column(String, index=True)  # e.g. abuse.flagged
    subject: Mapped[str] = mapped_column(String, index=True)  # public reference of the case
    data_json: Mapped[str] = mapped_column(Text, default="{}")


for _op in ("UPDATE", "DELETE"):
    event.listen(
        AuditLog.__table__,
        "after_create",
        DDL(
            f"CREATE TRIGGER IF NOT EXISTS audit_log_no_{_op.lower()} BEFORE {_op} ON audit_log "
            "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"
        ),
    )


def add(db: AsyncSession, action: str, subject: str, *, actor: str = SYSTEM, data: dict[str, Any] | None = None) -> None:
    """Add an entry to the caller's transaction, so the decision and its record are saved together or not at all."""
    db.add(AuditLog(actor=actor, action=action, subject=subject, data_json=json.dumps(data or {}, ensure_ascii=False, default=str)))


async def record(action: str, subject: str, *, actor: str = SYSTEM, data: dict[str, Any] | None = None) -> None:
    async with SessionLocal() as db:
        add(db, action, subject, actor=actor, data=data)
        await db.commit()


async def history(subject: str | None = None, *, areas: tuple[str, ...] = (), limit: int = 200) -> list[dict[str, Any]]:
    """Newest first. `areas` keeps only those parts of the log, e.g. ("abuse",): each role sees just its own."""
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if subject:
        q = q.where(AuditLog.subject == subject)
    if areas:
        q = q.where(or_(*(AuditLog.action.startswith(f"{a}.", autoescape=True) for a in areas)))
    async with SessionLocal() as db:
        rows = (await db.scalars(q)).all()
    return [
        {"id": r.id, "ts": r.ts.isoformat(), "actor": r.actor, "action": r.action, "subject": r.subject, "data": json.loads(r.data_json)}
        for r in rows
    ]
