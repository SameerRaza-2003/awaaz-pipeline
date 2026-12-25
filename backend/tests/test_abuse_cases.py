import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import audit, sessions
from app.abuse import cases, limits
from app.db import DispatchLog, SessionLocal, utcnow
from app.events import bus
from app.workflows import escalation, report

from .helpers import Scripts, awaaz_dump, drain
from .test_report import _to_review

STORY = "Two men followed her through the park at night and changed route whenever she did until she ran home"
RETOLD = "At night two men followed her through the park, changed route whenever she did, until she ran"
OTHER = "A senior colleague at a bank keeps sending messages asking for dinner and threatens her promotion"


async def _register(ref, story=STORY, area="Islamabad, F-9", country="PK"):
    sid = (await sessions.create_session(device_key=limits.device_key(ref * 4))).id
    return await cases.register(ref, sid, {"incident_summary": story, "city_area": area, "country": country}, messages=4)


async def test_retold_event_joins_the_first_report():
    await _register("AWZ-1")
    assert (await _register("AWZ-2", RETOLD, "islamabad f-9 park")).group_ref == "AWZ-1"
    assert (await _register("AWZ-3", STORY)).group_ref == "AWZ-1"
    assert await cases.group_of("AWZ-2") == ["AWZ-1", "AWZ-2", "AWZ-3"]
    linked = await audit.history("AWZ-2")
    assert linked[0]["action"] == "abuse.linked" and linked[0]["data"]["group"] == "AWZ-1"


@pytest.mark.parametrize("kw", [{"story": OTHER}, {"area": "Karachi"}, {"area": None}, {"country": "IN"}, {"story": ""}])
async def test_different_events_stay_separate(kw):
    await _register("AWZ-1")
    assert (await _register("AWZ-2", **kw)).group_ref == "AWZ-2"


async def test_old_reports_are_not_linked():
    await _register("AWZ-1")
    async with SessionLocal() as db:
        await db.execute(update(cases.AbuseCase).values(created_at=utcnow() - timedelta(days=8)))
        await db.commit()
    assert (await _register("AWZ-2")).group_ref == "AWZ-2"


async def test_story_and_area_are_not_readable_in_the_database():
    await _register("AWZ-1")
    dump = await awaaz_dump()
    assert "Islamabad" not in dump and "followed" not in dump


async def test_old_fingerprints_are_erased():
    await _register("AWZ-1")
    async with SessionLocal() as db:
        await db.execute(update(cases.AbuseCase).values(created_at=utcnow() - timedelta(days=31)))
        await db.execute(update(sessions.SessionRow).values(created_at=utcnow() - timedelta(days=31)))
        await db.commit()
    await cases.forget_old()
    async with SessionLocal() as db:
        row = await db.scalar(select(cases.AbuseCase))
        sess = await db.scalar(select(sessions.SessionRow))
    assert row.device_key is None and row.fingerprint_enc is None and sess.device_key is None


async def test_report_flow_registers_the_case(monkeypatch):
    s = Scripts().install()
    sid = await _to_review(monkeypatch, s)
    ref = (await report.confirm(sid, None, None))["public_ref"]
    await drain()
    async with SessionLocal() as db:
        row = await db.scalar(select(cases.AbuseCase).where(cases.AbuseCase.public_ref == ref))
    fp = cases.fingerprint(row)
    assert fp["area"] == "Lahore" and fp["messages"] == 2 and fp["vec"]


async def test_filing_survives_a_broken_safeguard(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("safeguard down")

    monkeypatch.setattr(cases, "embed_with_fallback", boom)
    s = Scripts().install()
    sid = await _to_review(monkeypatch, s)
    res = await report.confirm(sid, None, None)
    await drain()
    receipt = (await sessions.load_state(sid))["receipt"]
    assert receipt["public_ref"] == res["public_ref"] and receipt["police_submitted"]


async def test_press_is_told_when_a_linked_report_was_already_sent(monkeypatch):
    refs = []
    for _ in range(2):
        s = Scripts().install()
        sid = await _to_review(monkeypatch, s)
        refs.append((await report.confirm(sid, None, None))["public_ref"])
        await drain()
    assert await cases.group_of(refs[1]) == refs
    assert await cases.press_note(refs[1]) is None  # nothing was sent to the press yet
    bodies = {}
    for ref in refs:
        assert (await escalation.trigger_news(ref, f"news-{ref}"))["triggered"]
        out = [e for e in await bus.history(f"news-{ref}") if e["kind"] == "outbound"]
        bodies[ref] = json.dumps([e["data"]["body_preview"] for e in out])
    assert "same event" not in bodies[refs[0]]
    assert f"same event as {refs[0]}" in bodies[refs[1]]
    async with SessionLocal() as db:
        sent = (await db.scalars(select(DispatchLog).where(DispatchLog.kind == "news_email"))).all()
    assert len(sent) == 6  # linked, never lost: the second report still reaches every outlet


def test_note_is_added_once_and_before_the_case():
    body = cases.with_note("Hello\n\n--- Case description ---\nx\n--- End ---", "Note: linked.")
    assert body.index("Note: linked.") < body.index("--- Case")
    assert cases.with_note(body, "Note: linked.") == body and cases.with_note("x", None) == "x"
