"""Status reports for the higher authority: one for every status change an authority makes.

A change is saved first, in the police database, still marked as unreported. The report is made from it straight after,
and the scheduler makes any that are missing, so a crash in between cannot lose one.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import Boolean, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from app import audit
from app.config import get_settings
from app.db import Base, EscalationJob, SessionLocal, TZDateTime, utcnow
from app.police import service as police
from app.police.service import StatusChange

log = logging.getLogger(__name__)


class StatusReport(Base):
    __tablename__ = "status_reports"
    __table_args__ = (UniqueConstraint("public_ref", "change_id", name="uq_status_report"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_ref: Mapped[str] = mapped_column(String, index=True)
    change_id: Mapped[int] = mapped_column(Integer)
    previous_status: Mapped[str] = mapped_column(String)
    new_status: Mapped[str] = mapped_column(String)
    changed_at: Mapped[datetime] = mapped_column(TZDateTime, index=True)
    office: Mapped[str] = mapped_column(String, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline_at: Mapped[datetime] = mapped_column(TZDateTime)
    deadline_passed: Mapped[bool] = mapped_column(Boolean)  # when the change was made
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)
    # Set only by a person at the higher authority.
    outcome: Mapped[str] = mapped_column(String, default="pending")  # pending|verified|follow_up|more_info
    outcome_by: Mapped[str | None] = mapped_column(String, nullable=True)
    outcome_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


async def _deadline(db, change: StatusChange) -> datetime:
    """The case's own deadline. A demo skip brings it forward; a retried escalation job never pushes it back."""
    due = change.received_at + timedelta(seconds=get_settings().escalation_delay_seconds)
    job_due = await db.scalar(select(EscalationJob.due_at).where(EscalationJob.public_ref == change.public_ref))
    return min(due, job_due) if job_due else due


async def create(change: StatusChange) -> int | None:
    """Save the report and its audit entry together. None if this change already has a report."""
    async with SessionLocal() as db:
        deadline = await _deadline(db, change)
        report = StatusReport(
            public_ref=change.public_ref,
            change_id=change.change_id,
            previous_status=change.previous_status,
            new_status=change.new_status,
            changed_at=change.changed_at,
            office=change.office,
            note=change.note,
            deadline_at=deadline,
            deadline_passed=change.changed_at > deadline,
        )
        db.add(report)
        try:
            await db.flush()
            audit.add(db, "status.changed", change.public_ref, actor=change.changed_by, data={
                "report_id": report.id,
                "office": change.office,
                "previous_status": change.previous_status,
                "new_status": change.new_status,
                "changed_at": change.changed_at,
                "deadline_passed": report.deadline_passed,
                "note": change.note,
            })
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return None
        return report.id


async def process_changes() -> None:
    """Turn every unreported change into a report. Safe to run at any time, and never raises: the change itself is already saved."""
    try:
        changes = await police.unreported_changes()
    except Exception:
        log.exception("could not read unreported status changes")
        return
    for change in changes:
        try:
            await create(change)
            await police.mark_reported(change.change_id)
        except Exception:
            log.exception("status report for change %s failed; it will be retried", change.change_id)
