"""Misuse screening. The model may ask for a human review; only a person can clear a case it asked about."""

import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select

from app import audit
from app.abuse import cases
from app.abuse.cases import AbuseCase
from app.agents.misuse import REVIEW_STREAM, judge
from app.agents.runner import AgentFailed
from app.config import get_settings
from app.db import PublicReport, SessionLocal, utcnow
from app.events import bus

NOT_CHECKED = "The automatic misuse check could not run, so a person needs to look before this goes to the press."


async def submission_facts(row: AbuseCase) -> dict[str, Any]:
    """Counts only, all computed here. The model never sees device hashes, places or anyone's details in them."""
    now = row.created_at
    fp = cases.fingerprint(row)
    async with SessionLocal() as db:
        # Everything up to the moment of checking, so a flood that began after this report is visible at its deadline.
        recent = (await db.scalars(select(AbuseCase).where(AbuseCase.created_at > now - timedelta(days=30), AbuseCase.id != row.id))).all()
        total = await db.scalar(select(func.count(AbuseCase.id)))
        first = await db.scalar(select(func.min(AbuseCase.created_at)))
    mine = [c for c in recent if row.device_key and c.device_key == row.device_key]
    linked = [c for c in recent if c.group_ref == row.group_ref]

    def within(items: list[AbuseCase], hours: float) -> int:
        return sum(abs((c.created_at - now).total_seconds()) <= hours * 3600 for c in items)

    days_running = max(1.0, (utcnow() - first).total_seconds() / 86400) if first else 1.0
    return {
        "device_recognised": bool(row.device_key),
        "other_reports_from_this_device": {"within_1_hour": within(mine, 1), "within_24_hours": within(mine, 24), "within_30_days": len(mine)},
        "of_those_about_the_same_area": sum(cases.same_area(fp, cases.fingerprint(c)) for c in mine),
        "linked_reports_telling_the_same_story": {
            "from_this_device": sum(c in mine for c in linked),
            "from_other_devices": sum(c not in mine for c in linked),
        },
        "other_reports_on_the_whole_platform": {"within_1_hour": within(recent, 1), "within_24_hours": within(recent, 24)},
        "platform_average_reports_per_day": round((total or 0) / days_running, 1),
        "interview": {"minutes_from_opening_the_site_to_sending": round((fp.get("seconds") or 0) / 60, 1), "messages_written": fp.get("messages")},
    }


async def _load(public_ref: str) -> tuple[AbuseCase | None, PublicReport | None]:
    async with SessionLocal() as db:
        return await db.scalar(select(AbuseCase).where(AbuseCase.public_ref == public_ref)), await db.get(PublicReport, public_ref)


async def assess(public_ref: str, *, at_deadline: bool = False) -> None:
    """Ask the model about one report. At the deadline a case that could not be checked goes to a person."""
    if not get_settings().misuse_model_review:
        return
    row, report = await _load(public_ref)
    if row is None or report is None or row.review_state != "none":
        return  # once a person is involved, the model no longer has a say
    facts = await submission_facts(row)
    try:
        verdict = await judge(facts, report.public_text if report.public_clean else None)
    except AgentFailed:
        verdict = None
    async with SessionLocal() as db:
        row = await db.scalar(select(AbuseCase).where(AbuseCase.public_ref == public_ref))
        if row.review_state != "none":
            return
        row.facts_json = json.dumps(facts)
        row.assessed_at = utcnow()
        if verdict is None:
            row.assessment = "unavailable"
            if at_deadline:
                row.review_state, row.signs, row.explanation = "open", "not_checked", NOT_CHECKED
                audit.add(db, "abuse.held", public_ref, data={"signs": ["not_checked"]})
        elif verdict.suspicious:
            signs = list(dict.fromkeys(verdict.signs)) or ["other"]
            row.assessment, row.review_state, row.signs, row.explanation = "flagged", "open", ",".join(signs), verdict.explanation
            audit.add(db, "abuse.flagged", public_ref, data={"signs": signs, "explanation": verdict.explanation, "facts": facts})
            audit.add(db, "abuse.held", public_ref, data={"signs": signs})
        else:
            row.assessment, row.signs, row.explanation = "clear", "", verdict.explanation
        await db.commit()
    await bus.publish(REVIEW_STREAM, "status", node="misuse_agent", data={"public_ref": public_ref})


async def recheck(public_ref: str) -> None:
    """At the deadline: look again with everything that happened since. Reports from before the safeguards existed get a row."""
    row, report = await _load(public_ref)
    if row is None and report is not None:
        async with SessionLocal() as db:
            db.add(AbuseCase(public_ref=public_ref, group_ref=public_ref, created_at=report.created_at))
            await db.commit()
    await assess(public_ref, at_deadline=True)


async def press_hold(public_ref: str) -> bool:
    """True while the press must not be told: a person has the case, or nothing has checked it yet."""
    row, _ = await _load(public_ref)
    if row is not None and row.review_state != "none":
        return row.review_state != "cleared"
    return get_settings().misuse_model_review and (row is None or row.assessment != "clear")


async def screen(public_ref: str, session_id: str, record: dict[str, Any], *, messages: int = 0) -> None:
    """Runs beside the dispatch of a new report. A failure here is noted privately and never reaches the survivor's flow."""
    try:
        await cases.register(public_ref, session_id, record, messages=messages)
        await assess(public_ref)
    except Exception as e:  # noqa: BLE001
        await bus.publish(REVIEW_STREAM, "error", node="misuse_agent", data={"message": f"Screening {public_ref} failed: {type(e).__name__}: {e}"})
