import pytest
from sqlalchemy import delete, update
from sqlalchemy.exc import DatabaseError

from app import audit
from app.db import SessionLocal


async def test_history_is_newest_first_and_filterable():
    await audit.record("abuse.flagged", "AWZ-1", data={"signs": ["burst"]})
    await audit.record("abuse.cleared", "AWZ-1", actor="reviewer")
    await audit.record("abuse.flagged", "AWZ-2")
    assert [(e["action"], e["actor"]) for e in await audit.history("AWZ-1")] == [("abuse.cleared", "reviewer"), ("abuse.flagged", "system")]
    assert (await audit.history("AWZ-1"))[1]["data"] == {"signs": ["burst"]}
    assert len(await audit.history()) == 3


@pytest.mark.parametrize("stmt", [update(audit.AuditLog).values(actor="someone else"), delete(audit.AuditLog)])
async def test_entries_cannot_be_changed_or_deleted(stmt):
    await audit.record("abuse.flagged", "AWZ-1")
    async with SessionLocal() as db:
        with pytest.raises(DatabaseError, match="append-only"):
            await db.execute(stmt)
    assert [e["actor"] for e in await audit.history()] == ["system"]


async def test_entry_rolls_back_with_the_decision_it_records():
    async with SessionLocal() as db:
        audit.add(db, "abuse.cleared", "AWZ-1", actor="reviewer")
        await db.rollback()
    assert await audit.history() == []
