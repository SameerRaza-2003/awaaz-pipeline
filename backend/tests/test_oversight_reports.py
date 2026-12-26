import json
from datetime import timedelta

from sqlalchemy import select, update

from app import audit
from app.db import EscalationJob, SessionLocal, utcnow
from app.oversight import reports
from app.oversight.reports import StatusReport
from app.police import service
from app.police.db import Complaint, PoliceSession

from .helpers import awaaz_dump
from .test_status_changes import NAME, PHONE, file_complaint


async def all_reports() -> list[StatusReport]:
    async with SessionLocal() as db:
        return list((await db.scalars(select(StatusReport).order_by(StatusReport.id))).all())


async def _received(hours_ago):
    async with PoliceSession() as db:
        await db.execute(update(Complaint).values(received_at=utcnow() - timedelta(hours=hours_ago)))
        await db.commit()


async def test_every_status_change_makes_one_report_and_one_audit_entry():
    c = await file_complaint()
    assert await all_reports() == []  # filing is not a change by an authority
    await service.update_status(c.police_ref, "ACKNOWLEDGED", None, "officer")
    await service.update_status(c.police_ref, "RESOLVED", "case closed", "officer")
    rows = await all_reports()
    assert [(r.public_ref, r.previous_status, r.new_status, r.office, r.note, r.deadline_passed, r.outcome) for r in rows] == [
        ("AWZ-TEST-1", "NEW", "ACKNOWLEDGED", "Central Office", None, False, "pending"),
        ("AWZ-TEST-1", "ACKNOWLEDGED", "RESOLVED", "Central Office", "case closed", False, "pending"),
    ]
    log = await audit.history("AWZ-TEST-1")
    assert [(e["action"], e["actor"], e["data"]["new_status"], e["data"]["report_id"]) for e in log] == [
        ("status.changed", "officer", "RESOLVED", rows[1].id), ("status.changed", "officer", "ACKNOWLEDGED", rows[0].id)]


async def test_a_note_without_a_status_change_is_not_a_report():
    c = await file_complaint()
    await service.update_status(c.police_ref, "NEW", "still looking", "officer")
    assert await all_reports() == []


async def test_the_deadline_is_judged_at_the_moment_of_the_change():
    c = await file_complaint()
    await _received(23.9)
    await service.update_status(c.police_ref, "ACKNOWLEDGED", None, "officer")
    await _received(24.1)
    await service.update_status(c.police_ref, "RESOLVED", None, "officer")
    assert [r.deadline_passed for r in await all_reports()] == [False, True]


async def test_the_escalation_job_can_bring_the_deadline_forward_but_not_back():
    c = await file_complaint()
    async with SessionLocal() as db:
        db.add(EscalationJob(public_ref="AWZ-TEST-1", due_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    await service.update_status(c.police_ref, "ACKNOWLEDGED", None, "officer")
    await _received(25)
    async with SessionLocal() as db:
        await db.execute(update(EscalationJob).values(due_at=utcnow() + timedelta(minutes=1)))
        await db.commit()
    await service.update_status(c.police_ref, "RESOLVED", None, "officer")
    assert [r.deadline_passed for r in await all_reports()] == [True, True]


async def test_a_report_never_carries_her_identity():
    c = await file_complaint()
    await service.update_status(c.police_ref, "IN_PROGRESS", f"Met {NAME} ({PHONE}) at House No. 12, Model Town", "officer")
    report = (await all_reports())[0]
    stored = report.note + json.dumps(await audit.history())
    for secret in ("Ayesha", "Siddiqui", "1234567", "Model Town", c.police_ref):
        assert secret not in stored
    assert "Siddiqui" not in await awaaz_dump()


async def test_a_failed_report_does_not_fail_the_change_and_is_made_later(monkeypatch):
    c = await file_complaint()

    async def broken(change):
        raise RuntimeError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(reports, "create", broken)
        assert (await service.update_status(c.police_ref, "RESOLVED", None, "officer")).status == "RESOLVED"
    assert await all_reports() == []
    await reports.process_changes()
    await reports.process_changes()
    assert len(await all_reports()) == 1 and len(await audit.history("AWZ-TEST-1")) == 1


async def test_a_crash_before_marking_never_makes_a_second_report():
    c = await file_complaint()
    await service.update_status(c.police_ref, "RESOLVED", None, "officer")
    async with PoliceSession() as db:
        from app.police.db import StatusHistory

        await db.execute(update(StatusHistory).values(reported_at=None))
        await db.commit()
    await reports.process_changes()
    assert len(await all_reports()) == 1 and len(await audit.history("AWZ-TEST-1")) == 1
