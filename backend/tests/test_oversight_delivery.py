import asyncio

import pytest
from sqlalchemy import select, update

from app import audit, email_html, outbound
from app.config import get_settings
from app.db import DispatchLog, SessionLocal
from app.events import bus
from app.oversight import reports
from app.oversight.reports import StatusReport
from app.police import service
from app.workflows import escalation

from .helpers import drain
from .test_oversight_reports import all_reports
from .test_status_changes import NAME, file_complaint

ONE, TWO = "chief@oversight.example", "deputy@oversight.example"


@pytest.fixture
def configure(monkeypatch):
    def set_(**env):
        for k, v in {"HIGHER_AUTHORITY_EMAILS": f"{ONE},{TWO}", **env}.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()

    set_()
    return set_


@pytest.fixture
def mailbox(monkeypatch):
    sent = []

    class Sender:
        def send(self, to, subject, body, html=None):
            sent.append((to, subject, body, html))
            return f"<{len(sent)}@test>"

    monkeypatch.setattr(outbound, "email_sender_factory", Sender)
    return sent


async def _change(status="RESOLVED", note=None, **over):
    c = await file_complaint(**over)
    await service.update_status(c.police_ref, status, note, "officer")
    await drain()
    return c


async def _statuses():
    return [{d["to"]: d["status"] for d in (await reports.deliveries([r]))[r.id]} for r in await all_reports()]


async def _log():
    async with SessionLocal() as db:
        return (await db.scalars(select(DispatchLog).where(DispatchLog.kind == "oversight_email"))).all()


async def test_dry_run_records_one_message_per_recipient(configure):
    await _change()
    assert await _statuses() == [{ONE: "dry_run", TWO: "dry_run"}]
    assert len({r.public_ref for r in await _log()}) == 1 and len(await _log()) == 2


async def test_sandbox_uses_the_same_allowlist(configure, mailbox):
    configure(OUTBOUND_MODE="sandbox", OUTBOUND_ALLOWLIST=ONE, SMTP_USER="a@b.example", SMTP_APP_PASSWORD="x")
    await _change()
    assert await _statuses() == [{ONE: "sent", TWO: "blocked"}]
    assert [m[0] for m in mailbox] == [ONE]


async def test_the_email_has_every_required_field_and_no_identity(configure, mailbox):
    configure(OUTBOUND_MODE="live", SMTP_USER="a@b.example", SMTP_APP_PASSWORD="x")
    c = await _change("IN_PROGRESS", f"{NAME} gave a statement")
    assert [m[0] for m in mailbox] == [ONE, TWO]  # one recipient each
    _, subject, body, html = mailbox[0]
    for part in ("AWZ-TEST-1", "Previous status: New", "New status: In progress", "UTC", "Central Office", "not passed", "gave a statement"):
        assert part in body
    assert "survivor approved" not in html and "Status report" in html and "gave a statement" in html
    for secret in ("Ayesha", "Siddiqui", c.police_ref):
        assert secret not in subject + body + html


async def test_running_again_never_sends_twice(configure, mailbox):
    configure(OUTBOUND_MODE="live", SMTP_USER="a@b.example", SMTP_APP_PASSWORD="x")
    await _change()
    await reports.deliver((await all_reports())[0].id)
    await reports.catch_up()
    assert len(mailbox) == 2


async def test_an_interrupted_delivery_is_finished_later(configure):
    async def crashed(report_id):
        pass

    with pytest.MonkeyPatch.context() as m:
        m.setattr(reports, "deliver", crashed)
        await _change()
    assert await _statuses() == [{ONE: "pending", TWO: "pending"}]
    await reports.catch_up()
    assert await _statuses() == [{ONE: "dry_run", TWO: "dry_run"}]


async def test_a_new_recipient_does_not_receive_old_reports(configure):
    configure(HIGHER_AUTHORITY_EMAILS=ONE)
    await _change()
    configure()
    async with SessionLocal() as db:
        await db.execute(update(StatusReport).values(dispatched_at=None))
        await db.commit()
    await reports.catch_up()
    assert [r.recipient for r in await _log()] == [ONE]


async def test_without_a_recipient_the_report_is_still_kept(configure):
    configure(HIGHER_AUTHORITY_EMAILS="")
    await _change()
    assert await _statuses() == [{}] and await _log() == []


async def test_delivery_events_stay_off_the_authorities_stream(configure):
    await _change()
    assert not [e for e in await bus.history("police") if e["kind"] == "outbound"]
    assert len([e for e in await bus.history("oversight") if e["kind"] == "outbound"]) == 2


def test_other_emails_keep_their_wording():
    assert "the survivor approved it" in email_html.render("news_email", "s", "b")


async def test_the_scheduler_makes_and_sends_missing_reports(configure, monkeypatch):
    async def later():
        pass

    with pytest.MonkeyPatch.context() as m:
        m.setattr(reports, "process_changes", later)
        await _change()
    assert await all_reports() == []

    async def broken_tick():
        raise RuntimeError("escalation is broken")

    monkeypatch.setattr(escalation, "tick", broken_tick)
    stop = asyncio.Event()
    task = asyncio.create_task(escalation.scheduler_loop(stop))
    for _ in range(60):
        if any("dry_run" in s.values() for s in await _statuses()):
            break
        await asyncio.sleep(0.05)
    stop.set()
    escalation.wake()
    await asyncio.wait_for(task, 5)
    await drain()
    assert await _statuses() == [{ONE: "dry_run", TWO: "dry_run"}]


async def test_a_blocked_copy_can_be_sent_again_without_repeating_the_others(configure, mailbox):
    live = {"OUTBOUND_MODE": "sandbox", "SMTP_USER": "a@b.example", "SMTP_APP_PASSWORD": "x"}
    configure(OUTBOUND_ALLOWLIST=ONE, **live)
    await _change()
    configure(OUTBOUND_ALLOWLIST=f"{ONE},{TWO}", **live)
    assert await reports.resend(1, "oversight") is True
    assert [m[0] for m in mailbox] == [ONE, TWO] and await _statuses() == [{ONE: "sent", TWO: "sent"}]
    assert (await audit.history("AWZ-TEST-1"))[0]["action"] == "oversight.resent"
    assert await reports.resend(1, "oversight") is False and await reports.resend(9, "oversight") is None


async def test_a_report_made_before_recipients_were_set_can_be_sent(configure):
    configure(HIGHER_AUTHORITY_EMAILS="")
    await _change()
    assert await reports.resend(1, "oversight") is False
    configure()
    assert await reports.resend(1, "oversight") is True
    assert await _statuses() == [{ONE: "dry_run", TWO: "dry_run"}]
