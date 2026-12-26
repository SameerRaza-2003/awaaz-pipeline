import json

import httpx
import pytest
from sqlalchemy import select

from app import audit, sessions
from app.main import create_app
from app.police import service
from app.police.db import Complaint, PoliceSession

from .helpers import Scripts, awaaz_dump, drain
from .test_escalation import _police_ref
from .test_oversight_api import _login
from .test_report import _to_review

AGREED = {"name": "Zara K", "contact": "+92 311 5556677", "instructions": "Text first, weekday mornings only"}
SECRETS = ("Zara", "5556677", "weekday mornings")


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(with_lifespan=False)), base_url="http://t") as c:
        yield c


async def _send(client, monkeypatch, contact=None):
    sid = await _to_review(monkeypatch, Scripts().install())
    r = await client.post(f"/api/sessions/{sid}/report/confirm", json={"oversight_contact": contact} if contact else {})
    assert r.status_code == 200, r.text
    await drain()
    return sid, r.json()["public_ref"]


async def test_not_agreeing_is_the_default(client, monkeypatch):
    sid, ref = await _send(client, monkeypatch)
    assert await service.oversight_contact(ref) is None
    assert (await service.case_without_identity(ref))["contact_allowed"] is False
    assert (await sessions.load_state(sid))["receipt"]["oversight_contact_shared"] is False


async def test_what_she_agreed_to_is_encrypted_and_kept_from_the_authorities(client, monkeypatch):
    sid, ref = await _send(client, monkeypatch, AGREED)
    assert await service.oversight_contact(ref) == AGREED
    assert (await sessions.load_state(sid))["receipt"]["oversight_contact_shared"] is True
    async with PoliceSession() as db:
        stored = (await db.scalars(select(Complaint.oversight_contact_enc))).one()
    pref = await _police_ref(ref)
    client.headers["Authorization"] = f"Bearer {service.issue_token('officer')}"
    officer = (await client.get(f"/api/police/complaints/{pref}")).text + (await client.get("/api/police/complaints")).text
    for place in (stored, officer, await awaaz_dump(), json.dumps(await service.case_without_identity(ref))):
        assert not any(s in place for s in SECRETS)
    assert "contact_allowed" not in officer and "oversight_contact" not in officer


async def test_a_note_cannot_reveal_the_agreed_details(client, monkeypatch):
    _, ref = await _send(client, monkeypatch, AGREED)
    await service.update_status(await _police_ref(ref), "IN_PROGRESS", "Zara answered on 0311 5556677", "officer")
    note = (await service.case_without_identity(ref))["history"][-1]["note"]
    assert "Zara" not in note and "5556677" not in note


async def test_an_empty_contact_is_refused(client, monkeypatch):
    sid = await _to_review(monkeypatch, Scripts().install())
    r = await client.post(f"/api/sessions/{sid}/report/confirm", json={"oversight_contact": {"contact": "   "}})
    assert r.status_code == 422


async def test_she_can_withdraw(client, monkeypatch):
    sid, ref = await _send(client, monkeypatch, AGREED)
    assert (await client.post(f"/api/sessions/{sid}/report/withdraw-contact")).json() == {"withdrawn": True}
    assert await service.oversight_contact(ref) is None
    assert (await sessions.load_state(sid))["receipt"]["oversight_contact_shared"] is False
    assert [(e["action"], e["actor"]) for e in await audit.history(ref, areas=("oversight",))] == [("oversight.contact_withdrawn", "complainant")]
    assert (await client.post(f"/api/sessions/{sid}/report/withdraw-contact")).status_code == 409


async def test_only_the_platform_can_withdraw_by_reference(client, monkeypatch):
    _, ref = await _send(client, monkeypatch, AGREED)
    await _login(client)
    assert (await client.delete(f"/api/police/oversight-contact/{ref}")).status_code == 401
    assert await service.oversight_contact(ref) == AGREED


REASON = "The note says she was called, I want to confirm it"


async def _reveal(client, reason=REASON, report_id=1):
    return await client.post(f"/api/oversight/reports/{report_id}/contact", json={"reason": reason})


async def _reported(client, monkeypatch, contact=None):
    sid, ref = await _send(client, monkeypatch, contact)
    await service.update_status(await _police_ref(ref), "IN_PROGRESS", None, "officer")
    await drain()
    await _login(client)
    return sid, ref


async def test_a_reason_opens_the_details_and_is_recorded(client, monkeypatch):
    _, ref = await _reported(client, monkeypatch, AGREED)
    r = await _reveal(client)
    assert r.json() == AGREED and r.headers["cache-control"] == "no-store"
    entry = (await audit.history(ref))[0]
    assert (entry["action"], entry["actor"], entry["data"]) == ("oversight.contact_viewed", "oversight", {"report_id": 1, "reason": REASON})
    await _reveal(client, "Calling again about the second visit")
    assert [e["action"] for e in await audit.history(ref)].count("oversight.contact_viewed") == 2


async def test_the_details_appear_nowhere_else(client, monkeypatch):
    monkeypatch.setenv("HIGHER_AUTHORITY_EMAILS", "chief@oversight.example")
    await _reported(client, monkeypatch, AGREED)
    await _reveal(client)
    seen = [(await client.get(f"/api/oversight/{p}")).text for p in ("reports", "reports/1", "audit")] + [await awaaz_dump()]
    assert '"contact_allowed":true' in seen[1]
    assert not any(s in text for text in seen for s in SECRETS)


async def test_no_reason_no_details(client, monkeypatch):
    _, ref = await _reported(client, monkeypatch, AGREED)
    assert (await _reveal(client, "why not   ")).status_code == 422
    assert not [e for e in await audit.history(ref) if e["action"] == "oversight.contact_viewed"]


async def test_nothing_to_see_without_her_agreement_or_after_she_withdraws(client, monkeypatch):
    sid, ref = await _reported(client, monkeypatch, AGREED)
    await client.post(f"/api/sessions/{sid}/report/withdraw-contact")
    r = await _reveal(client)
    assert r.status_code == 404 and "not agreed" in r.json()["detail"]
    assert (await client.get("/api/oversight/reports/1")).json()["case"]["contact_allowed"] is False
    assert (await _reveal(client, report_id=99)).status_code == 404


async def test_if_it_cannot_be_recorded_it_is_not_shown(client, monkeypatch):
    await _reported(client, monkeypatch, AGREED)

    async def broken(*a, **k):
        raise RuntimeError("log unavailable")

    monkeypatch.setattr(audit, "record", broken)
    with pytest.raises(RuntimeError):
        await _reveal(client)
