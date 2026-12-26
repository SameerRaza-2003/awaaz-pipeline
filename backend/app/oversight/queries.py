"""What the oversight view reads and records. A person decides every outcome; nothing here verifies a report by itself."""

from datetime import datetime
from typing import Any

from sqlalchemy import func, select

from app.config import get_settings
from app.db import PublicReport, SessionLocal
from app.oversight.reports import StatusReport, deliveries
from app.police import service as police
from app.police.db import STATUSES

LIST_LIMIT = 500


def _view(r: StatusReport, sent: dict[int, list[dict]]) -> dict[str, Any]:
    return {
        "id": r.id,
        "public_ref": r.public_ref,
        "previous_status": r.previous_status,
        "new_status": r.new_status,
        "changed_at": r.changed_at.isoformat(),
        "office": r.office,
        "note": r.note,
        "deadline_at": r.deadline_at.isoformat(),
        "deadline_passed": r.deadline_passed,
        "outcome": r.outcome,
        "outcome_by": r.outcome_by,
        "outcome_at": r.outcome_at.isoformat() if r.outcome_at else None,
        "deliveries": sent[r.id],
    }


async def list_reports(
    *, office: str | None = None, status: str | None = None, since: datetime | None = None, until: datetime | None = None, outcome: str | None = None
) -> dict[str, Any]:
    """Newest change first. `since` is included, `until` is not."""
    where = []
    if office:
        where.append(StatusReport.office == office)
    if status:
        where.append(StatusReport.new_status == status)
    if since:
        where.append(StatusReport.changed_at >= since)
    if until:
        where.append(StatusReport.changed_at < until)
    if outcome:
        where.append(StatusReport.outcome == outcome)
    async with SessionLocal() as db:
        rows = list((await db.scalars(select(StatusReport).where(*where).order_by(StatusReport.changed_at.desc(), StatusReport.id.desc()).limit(LIST_LIMIT))).all())
        total = await db.scalar(select(func.count(StatusReport.id)).where(*where))
        waiting = await db.scalar(select(func.count(StatusReport.id)).where(StatusReport.outcome == "pending"))
        seen = (await db.scalars(select(StatusReport.office).distinct())).all()
    sent = await deliveries(rows)
    # Offices that were renamed or removed still have reports, so they stay in the filter.
    offices = {a.office for a in get_settings().police_accounts.values()} | set(seen)
    return {"reports": [_view(r, sent) for r in rows], "total": total, "waiting": waiting, "offices": sorted(offices), "statuses": STATUSES}


async def detail(report_id: int) -> dict[str, Any] | None:
    """The report next to the case it is about, so a person can compare them. Never the complainant's identity."""
    from app.workflows.escalation import escalation_info

    async with SessionLocal() as db:
        report = await db.get(StatusReport, report_id)
        if report is None:
            return None
        public = await db.get(PublicReport, report.public_ref)
    case = await police.case_without_identity(report.public_ref)
    if case:
        info = (await escalation_info([report.public_ref])).get(report.public_ref, {})
        case["escalated_to_news"] = info.get("escalated_to_news", False)
        case["public_text"] = public.public_text if public and public.public_clean else None
    return {**_view(report, await deliveries([report])), "case": case}
