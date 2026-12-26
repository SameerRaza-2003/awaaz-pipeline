import asyncio

from sqlalchemy import select, text

from app.config import get_settings
from app.police import db as police_db
from app.police import service
from app.police.db import PoliceSession, StatusHistory

NAME, PHONE = "Ayesha Siddiqui", "+923001234567"


async def file_complaint(public_ref="AWZ-TEST-1", **over):
    return await service.intake(service.ComplaintIn(**{
        "public_ref": public_ref, "full_text": f"{NAME} was harassed by her manager at work.", "complainant_name": NAME,
        "complainant_contact": PHONE, "complainant_address": "House No. 12, Model Town, Lahore", "accused": "Bilal Ahmed",
        "country": "PK", "city": "Model Town, Lahore", "harassment_type": "workplace", **over}))


async def _changes(police_ref):
    async with PoliceSession() as db:
        return (await db.scalars(select(StatusHistory).where(StatusHistory.police_ref == police_ref).order_by(StatusHistory.id))).all()


async def test_a_change_records_what_it_was_and_who_made_it(monkeypatch):
    monkeypatch.setenv("POLICE_EXTRA_ACCOUNTS", '[{"username": "north", "password": "pw", "office": "North Office"}]')
    get_settings.cache_clear()
    c = await file_complaint()
    assert (await service.update_status(c.police_ref, "acknowledged", " on it ", "officer")).status == "ACKNOWLEDGED"
    await service.update_status(c.police_ref, "RESOLVED", None, "north")
    rows = [(h.previous_status, h.status, h.office, h.changed_by, h.note) for h in await _changes(c.police_ref)]
    assert rows == [
        (None, "NEW", None, None, "Complaint received"),
        ("NEW", "ACKNOWLEDGED", "Central Office", "officer", "on it"),
        ("ACKNOWLEDGED", "RESOLVED", "North Office", "north", None),
    ]
    assert [h["note"] for h in (await service.detail(c.police_ref))["history"]] == ["Complaint received", "on it", "Updated by north"]


async def test_changes_saved_at_the_same_moment_form_one_chain():
    c = await file_complaint()
    await asyncio.gather(*(service.update_status(c.police_ref, s, None, "officer") for s in ("ACKNOWLEDGED", "IN_PROGRESS", "RESOLVED")))
    rows = (await _changes(c.police_ref))[1:]
    assert len(rows) == 3 and rows[0].previous_status == "NEW"
    assert all(b.previous_status == a.status for a, b in zip(rows, rows[1:]))
    assert (await service.get_complaint(c.police_ref)).status == rows[-1].status


async def test_an_older_database_gets_the_new_columns():
    async with PoliceSession() as db:
        for col in ("previous_status", "office", "changed_by", "reported_at"):
            await db.execute(text(f"ALTER TABLE status_history DROP COLUMN {col}"))
        await db.commit()
    await police_db.close_police_db()
    await police_db.init_police_db()
    c = await file_complaint()
    await service.update_status(c.police_ref, "RESOLVED", None, "officer")
    assert (await _changes(c.police_ref))[1].previous_status == "NEW"
