import asyncio
import json

import pytest
from sqlalchemy import select

from app import audit, sessions
from app.abuse import cases, limits, review
from app.agents import misuse
from app.agents.misuse import REVIEW_STREAM
from app.config import get_settings
from app.db import DispatchLog, SessionLocal
from app.events import bus
from app.workflows import report

from .helpers import Scripts, awaaz_dump, drain, final
from .test_report import _to_review


@pytest.fixture(autouse=True)
def model_on(monkeypatch):
    monkeypatch.setenv("MISUSE_MODEL_REVIEW", "true")
    get_settings.cache_clear()


def says(s: Scripts, suspicious: bool, signs=(), times=1):
    for _ in range(times):
        s.add("misuse_agent", final("MisuseAssessment", suspicious=suspicious, signs=list(signs), explanation="Pattern explanation for the reviewer."))


async def case_row(ref) -> cases.AbuseCase:
    async with SessionLocal() as db:
        return await db.scalar(select(cases.AbuseCase).where(cases.AbuseCase.public_ref == ref))


async def submit(monkeypatch, s: Scripts) -> tuple[str, str]:
    sid = await _to_review(monkeypatch, s)
    ref = (await report.confirm(sid, None, None))["public_ref"]
    await drain()
    return sid, ref


async def test_flagged_report_is_filed_and_shared_as_usual(monkeypatch):
    s = Scripts().install()
    says(s, True, ["flooding", "scripted"])
    sid, ref = await submit(monkeypatch, s)
    row = await case_row(ref)
    assert (row.assessment, row.review_state, row.signs) == ("flagged", "open", "flooding,scripted")
    assert [e["action"] for e in await audit.history(ref)] == ["abuse.held", "abuse.flagged"]
    receipt = (await sessions.load_state(sid))["receipt"]
    assert receipt["police_submitted"] and receipt["communities"] and receipt["escalation_due_at"]
    async with SessionLocal() as db:
        assert await db.scalar(select(DispatchLog).where(DispatchLog.kind == "community_email"))


async def test_clear_report_is_not_flagged(monkeypatch):
    s = Scripts().install()
    says(s, False)
    _, ref = await submit(monkeypatch, s)
    row = await case_row(ref)
    assert (row.assessment, row.review_state) == ("clear", "none") and await audit.history(ref) == []


async def test_filing_does_not_wait_for_the_model(monkeypatch):
    gate = asyncio.Event()

    async def slow(*a, **k):
        await gate.wait()
        return misuse.MisuseAssessment(suspicious=True, signs=["burst"], explanation="x")

    monkeypatch.setattr(review, "judge", slow)
    s = Scripts().install()
    sid = await _to_review(monkeypatch, s)
    await report.confirm(sid, None, None)
    for _ in range(200):
        if (await sessions.get_session(sid)).phase == "sent":
            break
        await asyncio.sleep(0.02)
    assert (await sessions.load_state(sid))["receipt"]["police_submitted"]
    gate.set()
    await drain()


async def test_model_failure_is_not_a_flag_at_submission(monkeypatch):
    s = Scripts().install()  # no script for the misuse agent: it fails
    _, ref = await submit(monkeypatch, s)
    row = await case_row(ref)
    assert (row.assessment, row.review_state) == ("unavailable", "none") and await audit.history(ref) == []


async def test_screening_is_invisible_outside_the_review_stream(monkeypatch):
    s = Scripts().install()
    says(s, True, ["flooding"])
    sid, ref = await submit(monkeypatch, s)
    seen = json.dumps([await bus.history(x) for x in (sid, "system", "police")])
    for word in ("misuse", "flooding", "Pattern explanation"):
        assert word not in seen
    assert "misuse_agent" in json.dumps(await bus.history(REVIEW_STREAM))
    dump = await awaaz_dump()
    for secret in ("Ayesha", "Bilal", "Zenith", "Model Town"):
        assert secret not in dump


async def test_facts_describe_the_pattern_without_identifying_anyone():
    record = {"incident_summary": "Staff at the cafe stared and made remarks about her clothes", "city_area": "Lahore", "country": "PK"}
    for i in range(4):
        sid = (await sessions.create_session(device_key=limits.device_key("d" * 32))).id
        await cases.register(f"AWZ-{i}", sid, record, messages=2)
    other = (await sessions.create_session(device_key=limits.device_key("e" * 32))).id
    await cases.register("AWZ-9", other, {**record, "incident_summary": "Her cousin sends threatening messages"}, messages=8)
    facts = await review.submission_facts(await case_row("AWZ-0"))  # later reports count too
    assert facts["other_reports_from_this_device"] == {"within_1_hour": 3, "within_24_hours": 3, "within_30_days": 3}
    assert facts["of_those_about_the_same_area"] == 3
    assert facts["linked_reports_telling_the_same_story"] == {"from_this_device": 3, "from_other_devices": 0}
    assert facts["other_reports_on_the_whole_platform"]["within_1_hour"] == 4
    assert "Lahore" not in json.dumps(facts) and limits.device_key("d" * 32) not in json.dumps(facts)


async def test_private_guidance_reaches_the_prompt(monkeypatch):
    monkeypatch.setenv("MISUSE_PRIVATE_GUIDANCE", "Watch for the word xyzzy.")
    get_settings.cache_clear()
    assert "xyzzy" in misuse.misuse_agent().system_prompt
