import asyncio
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app import llm, sessions
from app.abuse import limits
from app.config import get_settings
from app.db import DispatchLog, SessionLocal, utcnow
from app.llm import ScriptedChatModel
from app.main import create_app
from app.workflows import emergency, report

from .helpers import Scripts, drain
from .test_report import _to_review

DEVICE = "d" * 32
CONTACT = "+923001234567"


@pytest.fixture
def limit(monkeypatch):
    def set_(**kw):
        for k, v in kw.items():
            monkeypatch.setenv(k.upper(), str(v))
        get_settings.cache_clear()

    return set_


async def _session(device=DEVICE):
    return (await sessions.create_session(device_key=limits.device_key(device))).id


async def test_new_reports_are_limited_per_device(limit):
    limit(limit_report_starts=2)
    for _ in range(2):
        await report.start(await _session(), True)
    with pytest.raises(report.FlowError) as e:
        await report.start(await _session(), True)
    assert e.value.status == 429 and "15" in e.value.message
    # another device, and browsers that send no id, are not affected
    await report.start(await _session("e" * 32), True)
    for _ in range(3):
        await report.start(await _session(None), True)


async def test_reopening_the_same_interview_is_free(limit):
    limit(limit_report_starts=1)
    sid = await _session()
    first = await report.start(sid, True)
    assert await report.start(sid, True) == first


async def test_limit_opens_again_after_the_window(limit):
    limit(limit_report_starts=1, limit_report_window_s=60)
    await report.start(await _session(), True)
    async with SessionLocal() as db:
        await db.execute(update(limits.RateHit).values(created_at=utcnow() - timedelta(seconds=61)))
        await db.commit()
    await report.start(await _session(), True)


async def test_simultaneous_attempts_cannot_share_the_last_place(limit):
    limit(limit_messages=3)
    assert sum(await asyncio.gather(*(limits.allow("message", "k") for _ in range(10)))) == 3


async def test_a_written_report_is_always_sent(monkeypatch, limit):
    """The submission limit stops the next interview, never a report that is ready to go to the authorities."""
    s = Scripts().install()
    limit(limit_report_submissions=1)
    sid = await _to_review(monkeypatch, s)
    async with SessionLocal() as db:
        row = await db.get(sessions.SessionRow, sid)
        row.device_key = limits.device_key(DEVICE)
        await db.commit()
    await limits.record("report_submit", limits.device_key(DEVICE))
    assert (await report.confirm(sid, None, None))["public_ref"]
    await drain()
    with pytest.raises(report.FlowError):
        await report.start(await _session(), True)


async def test_messages_are_limited(limit):
    limit(limit_messages=1)
    Scripts().install()
    sid = await _session()
    await report.start(sid, True)
    await report.message(sid, "hello")
    with pytest.raises(report.FlowError) as e:
        await report.message(sid, "hello again")
    assert e.value.status == 429


async def test_discord_tests_are_limited_per_contact_across_devices(limit):
    limit(limit_contact_tests=2)
    hook = "https://discord.com/api/webhooks/123456789/" + "x" * 30
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(with_lifespan=False)), base_url="http://t") as c:
        codes = []
        for i in range(3):
            r = await c.post("/api/sessions", json={}, headers={"X-Awaaz-Device": f"{i}" * 32})
            sid = r.json()["session_id"]
            await c.put(f"/api/sessions/{sid}/settings", json={"trusted_contact": {"name": "Sara", "discord_webhook": hook}})
            codes.append((await c.post(f"/api/sessions/{sid}/discord-test")).status_code)
    assert codes == [200, 200, 429]


async def _emergency(device=DEVICE):
    sid = await _session(device)
    await sessions.set_trusted_contact(sid, "Sara", CONTACT)
    em = await emergency.start(sid, {"lat": 31.5, "lng": 74.3}, None)
    await asyncio.gather(*list(emergency._tasks))
    async with SessionLocal() as db:
        rows = (await db.scalars(select(DispatchLog).where(DispatchLog.public_ref == f"em{em}:alert"))).all()
    return sid, {r.kind: r.status for r in rows}


async def test_repeated_emergencies_stop_ringing_but_always_text(limit):
    limit(limit_contact_calls=2, limit_report_starts=1, limit_messages=1, tracking_interval_s=0)
    llm.set_model_override(lambda name: ScriptedChatModel(script=[RuntimeError("down")]))
    results = [(await _emergency())[1] for _ in range(2)]
    assert results == [{"sms": "dry_run", "call": "dry_run"}] * 2
    sid, third = await _emergency()
    assert third == {"sms": "dry_run", "call": "rate_limited"}
    assert (await emergency.tracking_update(sid, 31.6, 74.4, 5))["sent"]


async def test_device_id_is_never_stored():
    sid = await _session()
    row = await sessions.get_session(sid)
    assert row.device_key and DEVICE not in row.device_key
    assert limits.device_key("short") is None and limits.device_key(None) is None


async def test_old_hits_are_forgotten():
    await limits.record("message", "k")
    async with SessionLocal() as db:
        await db.execute(update(limits.RateHit).values(created_at=utcnow() - timedelta(days=2)))
        await db.commit()
    await limits.forget_old()
    async with SessionLocal() as db:
        assert (await db.scalars(select(limits.RateHit))).all() == []
