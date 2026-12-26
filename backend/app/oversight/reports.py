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
from app.db import Base, DispatchLog, EscalationJob, SessionLocal, TZDateTime, utcnow
from app.outbound import guard
from app.police import service as police
from app.police.service import StatusChange
from app.workflows.emergency import spawn

log = logging.getLogger(__name__)

EMAIL_KIND = "oversight_email"
OVERSIGHT_STREAM = "oversight"  # delivery events go here; no authority or survivor can read this stream
_delivering: set[int] = set()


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
    recipients: Mapped[str] = mapped_column(Text, default="")  # fixed when made, so a new address never gets old reports
    dispatched_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)  # every recipient was tried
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
            recipients=",".join(get_settings().higher_authority_recipients),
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
            report_id = await create(change)
            await police.mark_reported(change.change_id)
            if report_id is not None:
                spawn(deliver(report_id))  # the officer does not wait for the mail server
        except Exception:
            log.exception("status report for change %s failed; it will be retried", change.change_id)


# ---------------- delivery, always through the Outbound Guard ----------------


def dispatch_key(report: StatusReport) -> str:
    """One key per report: the guard sends it at most once to each recipient."""
    return f"{report.public_ref}:status:{report.change_id}"


def _human(status: str) -> str:
    return status.replace("_", " ").capitalize()


def _time(value: datetime) -> str:
    return value.strftime("%d %B %Y, %H:%M UTC").lstrip("0")


def email_for(report: StatusReport) -> tuple[str, str]:
    subject = f"Status report {report.public_ref}: {_human(report.previous_status)} to {_human(report.new_status)}"
    body = (
        "An authority changed the status of a complaint. Please verify it in the oversight view.\n\n"
        f"Case reference: {report.public_ref}\n"
        f"Previous status: {_human(report.previous_status)}\n"
        f"New status: {_human(report.new_status)}\n"
        f"Time of change: {_time(report.changed_at)}\n"
        f"Authority office: {report.office}\n"
        f"Deadline: {_time(report.deadline_at)} ({'passed before this change' if report.deadline_passed else 'not passed at the time of this change'})\n"
        f"Note: {report.note or 'None entered'}"
    )
    return subject, body


async def deliver(report_id: int) -> None:
    if report_id in _delivering:
        return
    _delivering.add(report_id)
    try:
        async with SessionLocal() as db:
            report = await db.get(StatusReport, report_id)
        subject, body = email_for(report)
        for to in filter(None, report.recipients.split(",")):  # one message each, never a shared list
            await guard.dispatch(kind=EMAIL_KIND, key=dispatch_key(report), recipient=to, session_id=OVERSIGHT_STREAM,
                                 payload={"subject": subject, "body": body}, agent="oversight", node="status_report")
        async with SessionLocal() as db:
            (await db.get(StatusReport, report_id)).dispatched_at = utcnow()
            await db.commit()
    except Exception:
        log.exception("delivery of status report %s failed; it will be retried", report_id)
    finally:
        _delivering.discard(report_id)


async def catch_up() -> None:
    """Run by the scheduler: finish whatever a crash or an error interrupted. The guard never repeats a send."""
    await process_changes()
    async with SessionLocal() as db:
        waiting = (await db.scalars(select(StatusReport.id).where(StatusReport.dispatched_at.is_(None)))).all()
    for report_id in waiting:
        await deliver(report_id)


async def deliveries(reports: list[StatusReport]) -> dict[int, list[dict]]:
    """What happened to each copy of each report."""
    async with SessionLocal() as db:
        rows = (await db.scalars(select(DispatchLog).where(
            DispatchLog.kind == EMAIL_KIND, DispatchLog.public_ref.in_([dispatch_key(r) for r in reports])))).all()
    sent = {(r.public_ref, r.recipient): r for r in rows}
    out: dict[int, list[dict]] = {}
    for report in reports:
        out[report.id] = []
        for to in filter(None, report.recipients.split(",")):
            row = sent.get((dispatch_key(report), to))
            out[report.id].append({"to": to, "status": row.status if row else "pending", "error": row.error if row else None})
    return out


async def resend(report_id: int, actor: str) -> bool | None:
    """Try again for recipients the guard blocked or could not reach. False if there is nothing to retry, None if unknown."""
    async with SessionLocal() as db:
        report = await db.get(StatusReport, report_id)
    if report is None:
        return None
    current = get_settings().higher_authority_recipients
    copies = (await deliveries([report]))[report_id]
    if not (any(c["status"] in ("blocked", "failed") for c in copies) or (not copies and current)):
        return False
    async with SessionLocal() as db:
        report = await db.get(StatusReport, report_id)
        report.recipients = report.recipients or ",".join(current)  # made before any recipient was configured
        audit.add(db, "oversight.resent", report.public_ref, actor=actor, data={"report_id": report_id})
        await db.commit()
    await deliver(report_id)  # copies that already went out are skipped by the guard
    return True
