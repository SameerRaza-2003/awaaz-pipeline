"""Misuse screening. The model may ask for a human review; only a person can clear a case it asked about."""

import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update

from app import audit
from app.abuse import cases
from app.abuse.cases import AbuseCase
from app.agents.misuse import REVIEW_STREAM, judge
from app.agents.runner import AgentFailed
from app.config import get_settings
from app.db import EscalationJob, PublicReport, SessionLocal, utcnow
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


# ---------------- the reviewer's queue ----------------


def _summary(row: AbuseCase, report: PublicReport | None, job: EscalationJob | None) -> dict[str, Any]:
    return {
        "public_ref": row.public_ref,
        "submitted_at": row.created_at.isoformat(),
        "state": row.review_state,
        "signs": [s for s in row.signs.split(",") if s],
        "explanation": row.explanation,
        "deadline_at": job.due_at.isoformat() if job else None,
        "press_waiting": bool(job and job.state == "held"),  # only this review stands between the case and the press
        "cancelled": bool(report and report.escalation_cancelled),
        "public_on_hold": bool(report and not report.public_clean),
    }


async def _rows(public_ref: str | None = None) -> list[tuple[AbuseCase, PublicReport | None, EscalationJob | None]]:
    q = (
        select(AbuseCase, PublicReport, EscalationJob)
        .outerjoin(PublicReport, PublicReport.public_ref == AbuseCase.public_ref)
        .outerjoin(EscalationJob, EscalationJob.public_ref == AbuseCase.public_ref)
        .where(AbuseCase.review_state != "none")  # cases nobody asked about are not shown to reviewers
        .order_by(AbuseCase.id.desc())
    )
    if public_ref:
        q = q.where(AbuseCase.public_ref == public_ref)
    async with SessionLocal() as db:
        return [tuple(r) for r in (await db.execute(q)).all()]


async def queue() -> list[dict[str, Any]]:
    return [_summary(*r) for r in await _rows()]


async def detail(public_ref: str) -> dict[str, Any] | None:
    """Only what is needed to judge the pattern: never the full complaint, the authorities' reference or any identity."""
    rows = await _rows(public_ref)
    if not rows:
        return None
    row, report, job = rows[0]
    return {
        **_summary(row, report, job),
        "public_text": (report.public_text or None) if report else None,
        "facts": json.loads(row.facts_json) if row.facts_json else None,
        "linked": [r for r in await cases.group_of(public_ref) if r != public_ref],
        "history": await audit.history(public_ref, areas=("abuse",)),
    }


async def decide(public_ref: str, decision: str, reason: str, reviewer: str) -> bool:
    """Record a person's decision. False if the case is not (or no longer) waiting for one."""
    from app.workflows import escalation

    state = "cleared" if decision == "clear" else "held"
    async with SessionLocal() as db:
        res = await db.execute(
            update(AbuseCase).where(AbuseCase.public_ref == public_ref, AbuseCase.review_state.in_(("open", "held"))).values(review_state=state)
        )
        if res.rowcount != 1:
            return False
        audit.add(db, f"abuse.review_{decision}", public_ref, actor=reviewer, data={"reason": reason})
        await db.commit()
    if decision == "clear":
        await escalation.release(public_ref)
    return True
