import asyncio
import json

import pytest
from sqlalchemy import select

from app import audit, sessions
from app.abuse import cases, limits, review
from app.agents import misuse
from app.agents.misuse import REVIEW_STREAM
from app.config import get_settings
from app.db import DispatchLog, EscalationJob, SessionLocal
from app.events import bus
from app.police import service
from app.workflows import escalation, report

from .helpers import Scripts, awaaz_dump, drain, final, tool_call
from .test_escalation import _clock, _news, _police_ref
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


# ---------------- press hold ----------------


async def job_state(ref):
    async with SessionLocal() as db:
        return await db.scalar(select(EscalationJob.state).where(EscalationJob.public_ref == ref))


async def test_flagged_case_is_held_at_the_deadline(monkeypatch):
    s = Scripts().install()
    says(s, True, ["flooding"])
    sid, ref = await submit(monkeypatch, s)
    s.add("police_status_agent", tool_call("get_complaint_status", police_ref=await _police_ref(ref)), tool_call("trigger_news_escalation", public_ref=ref),
          final("StatusDecision", status="NEW", addressed=False, escalated=False, reason="not allowed right now"))
    _clock(monkeypatch, 25)
    await escalation.tick()
    assert await job_state(ref) == "held" and await _news(ref) == []
    assert await escalation.tick() == 0  # it waits for a person, not for another try
    # calling the trigger directly does not get around the hold either
    assert (await escalation.trigger_news(ref, "s"))["triggered"] is False
    # she is told plainly, the authorities learn nothing beyond the passed deadline
    assert any(e["data"].get("held") for e in await bus.history(sid))
    info = (await escalation.escalation_info([ref]))[ref]
    assert info["escalation_state"] == "pending" and info["escalation_result"] is None
    outside = json.dumps([await bus.history("police"), await bus.history("system")]).lower()
    assert "held" not in outside and "misuse" not in outside and "flag" not in outside and "person" not in outside


async def test_clear_case_is_checked_again_at_the_deadline_and_escalates(monkeypatch):
    s = Scripts().install()
    says(s, False, times=2)
    _, ref = await submit(monkeypatch, s)
    _clock(monkeypatch, 25)
    await escalation.tick()
    assert len(await _news(ref)) == 3 and await job_state(ref) == "done"


async def test_flood_that_starts_later_is_caught_at_the_deadline(monkeypatch):
    s = Scripts().install()
    says(s, False)
    _, ref = await submit(monkeypatch, s)
    says(s, True, ["burst"])
    _clock(monkeypatch, 25)
    await escalation.tick()
    assert await _news(ref) == [] and (await case_row(ref)).review_state == "open"


async def test_unchecked_case_goes_to_a_person_not_to_the_press(monkeypatch):
    s = Scripts().install()  # the model is down at submission and at the deadline
    _, ref = await submit(monkeypatch, s)
    _clock(monkeypatch, 25)
    await escalation.tick()
    row = await case_row(ref)
    assert await _news(ref) == [] and (row.review_state, row.signs) == ("open", "not_checked")
    assert (await audit.history(ref))[0]["action"] == "abuse.held"


async def test_report_from_before_the_safeguards_is_still_checked(monkeypatch):
    s = Scripts().install()
    _, ref = await submit(monkeypatch, s)
    async with SessionLocal() as db:
        await db.delete(await db.scalar(select(cases.AbuseCase)))
        await db.commit()
    says(s, False)
    _clock(monkeypatch, 25)
    await escalation.tick()
    assert len(await _news(ref)) == 3


async def test_addressed_case_needs_no_review(monkeypatch):
    s = Scripts().install()
    _, ref = await submit(monkeypatch, s)
    await service.update_status(await _police_ref(ref), "IN_PROGRESS", None, "officer")
    _clock(monkeypatch, 25)
    await escalation.tick()
    assert await job_state(ref) == "done" and (await case_row(ref)).review_state == "none"


async def test_survivor_can_cancel_a_held_case(monkeypatch):
    s = Scripts().install()
    says(s, True, ["flooding"])
    _, ref = await submit(monkeypatch, s)
    _clock(monkeypatch, 25)
    await escalation.tick()
    assert await escalation.cancel(ref)
    assert await job_state(ref) == "cancelled"
    await escalation.release(ref)
    assert await escalation.tick() == 0 and await _news(ref) == []
