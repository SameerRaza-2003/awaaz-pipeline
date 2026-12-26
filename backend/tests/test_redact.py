import json

import pytest
from sqlalchemy import update

from app.oversight import reports
from app.police import service
from app.police.db import Complaint, PoliceSession
from app.police.redact import WITHHELD

from .test_status_changes import NAME, PHONE, file_complaint


@pytest.fixture(autouse=True)
def not_reported_yet(monkeypatch):
    async def later():
        pass

    monkeypatch.setattr(reports, "process_changes", later)


async def _shared_note(note, **over):
    c = await file_complaint(**over)
    await service.update_status(c.police_ref, "IN_PROGRESS", note, "officer")
    return (await service.unreported_changes())[0].note


@pytest.mark.parametrize("note, gone, kept", [
    (f"Called {NAME} on {PHONE}, statement taken", ["Ayesha", "Siddiqui", "1234567"], "statement taken"),
    ("Aisha confirmed the dates", ["Aisha"], "confirmed the dates"),  # another spelling
    ("عائشہ صدیقی نے بیان دیا", ["صدیقی"], "بیان"),  # Urdu script
    ("Visited House No. 12, Model Town", ["12", "Model"], "Visited"),
    ("Wrote to someone@example.com, CNIC 35202-1234567-1", ["someone@", "35202"], "Wrote to"),
    ("Bilal has been questioned", ["Bilal"], "has been questioned"),
])
async def test_identifying_details_are_taken_out_of_notes(note, gone, kept):
    shared = await _shared_note(note)
    assert kept in shared and not any(g in shared for g in gone)


async def test_ordinary_notes_are_unchanged():
    note = "Inquiry opened on 2026-03-14 at 10:30, two witnesses interviewed."
    assert await _shared_note(note) == note
    assert (await _shared_note(None, public_ref="AWZ-TEST-2")) is not None  # still the first change
    assert (await service.unreported_changes())[1].note is None


async def test_a_note_that_cannot_be_cleaned_is_withheld():
    assert await _shared_note("Number is 12 then 34 then 567 in parts") == WITHHELD


async def test_a_note_is_withheld_when_the_identity_cannot_be_read():
    c = await file_complaint()
    await service.update_status(c.police_ref, "RESOLVED", f"Spoke to {NAME}", "officer")
    async with PoliceSession() as db:
        await db.execute(update(Complaint).values(complainant_name_enc="not a valid token"))
        await db.commit()
    assert (await service.unreported_changes())[0].note == WITHHELD


async def test_the_case_view_carries_no_identity():
    c = await file_complaint()
    await service.update_status(c.police_ref, "RESOLVED", f"Spoke to {NAME}", "officer")
    dump = json.dumps(await service.case_without_identity("AWZ-TEST-1"))
    for secret in ("Ayesha", "Siddiqui", "1234567", "Model Town", "Bilal", "her manager", c.police_ref):
        assert secret not in dump
