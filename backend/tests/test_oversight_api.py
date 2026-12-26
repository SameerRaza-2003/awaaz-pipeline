from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import update

from app import accounts, audit
from app.api import oversight
from app.api import review as review_api
from app.config import get_settings
from app.db import SessionLocal
from app.main import create_app
from app.oversight.reports import StatusReport
from app.police import service

from .test_status_changes import NAME, file_complaint


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(with_lifespan=False)), base_url="http://t") as c:
        yield c


async def _login(c):
    r = await c.post("/api/oversight/login", json={"username": "oversight", "password": "awaaz-oversight"})
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"


def _routes():
    return [(m, r.path) for r in oversight.router.routes for m in r.methods if r.path != "/api/oversight/login"]


async def test_no_other_account_can_open_any_oversight_route(client):
    tokens = ["", "x.y", ".", service.issue_token("officer"), service.issue_token("oversight"),
              review_api.issue_token("oversight"), accounts.issue_token("oversight"), oversight.issue_token("officer")]
    for method, path in _routes():
        url = path.replace("{report_id}", "1")
        for t in tokens:
            r = await client.request(method, url, headers={"Authorization": f"Bearer {t}"}, json={"outcome": "verified", "findings": "let me in"})
            assert r.status_code == 401, (method, url, t)
    for u, p in (("officer", "awaaz-demo"), ("oversight", "awaaz-demo"), ("oversight", ""), ("övërsight", "x")):
        assert (await client.post("/api/oversight/login", json={"username": u, "password": p})).status_code == 401


async def test_the_oversight_login_opens_nothing_else(client):
    await _login(client)
    assert (await client.get("/api/oversight/me")).json() == {"username": "oversight"}
    for path in ("/api/police/complaints", "/api/police/events", "/api/review/cases", "/api/me"):
        assert (await client.get(path)).status_code == 401
    assert (await client.patch("/api/police/complaints/BH-1/status", json={"status": "RESOLVED"})).status_code == 401
    assert (await client.post("/api/police/login", json={"username": "oversight", "password": "awaaz-oversight"})).status_code == 401


async def test_removing_the_account_ends_its_logins(client, monkeypatch):
    await _login(client)
    monkeypatch.setenv("OVERSIGHT_USER", "someone.else")
    get_settings.cache_clear()
    assert (await client.get("/api/oversight/me")).status_code == 401


async def test_signing_in_is_recorded(client):
    await _login(client)
    assert [(e["action"], e["actor"]) for e in await audit.history()] == [("oversight.signed_in", "oversight")]


@pytest.fixture
async def three_reports(monkeypatch):
    """1: Central to ACKNOWLEDGED on the 1st, 2: North to RESOLVED on the 2nd, 3: Central to RESOLVED on the 3rd."""
    monkeypatch.setenv("POLICE_EXTRA_ACCOUNTS", '[{"username": "north", "password": "pw", "office": "North Office"}]')
    get_settings.cache_clear()
    a, b = await file_complaint("AWZ-A"), await file_complaint("AWZ-B")
    await service.update_status(a.police_ref, "ACKNOWLEDGED", f"{NAME} was called", "officer")
    await service.update_status(b.police_ref, "RESOLVED", None, "north")
    await service.update_status(a.police_ref, "RESOLVED", None, "officer")
    async with SessionLocal() as db:
        for i in (1, 2, 3):
            await db.execute(update(StatusReport).where(StatusReport.id == i).values(changed_at=datetime(2026, 3, i, 12, tzinfo=UTC)))
        await db.commit()
    return a, b


@pytest.mark.parametrize("params, ids", [
    ({}, [3, 2, 1]),
    ({"authority": "Central Office"}, [3, 1]),
    ({"status": "RESOLVED"}, [3, 2]),
    ({"from": "2026-03-02T00:00:00Z"}, [3, 2]),
    ({"to": "2026-03-02T12:00:00Z"}, [1]),  # the end is not included
    ({"from": "2026-03-02T17:00:00+05:00", "to": "2026-03-02T17:01:00+05:00"}, [2]),  # local time
    ({"authority": "Central Office", "status": "RESOLVED", "from": "2026-03-01T00:00:00Z", "to": "2026-03-04T00:00:00Z"}, [3]),
    ({"outcome": "verified"}, []),
])
async def test_filters(client, three_reports, params, ids):
    await _login(client)
    d = (await client.get("/api/oversight/reports", params=params)).json()
    assert [r["id"] for r in d["reports"]] == ids and d["total"] == len(ids)
    assert d["offices"] == ["Central Office", "North Office"] and d["waiting"] == 3


async def test_bad_filters_are_refused(client):
    await _login(client)
    for params in ({"status": "BOGUS"}, {"from": "yesterday"}, {"outcome": "x"}, {"to": "2026-03-02T12:00:00"}):
        assert (await client.get("/api/oversight/reports", params=params)).status_code == 422


async def test_a_report_opens_next_to_its_case_without_identity(client, three_reports):
    await _login(client)
    r = await client.get("/api/oversight/reports/1")
    d = r.json()
    assert (d["new_status"], d["outcome"], d["case"]["status"]) == ("ACKNOWLEDGED", "pending", "RESOLVED")
    assert [h["status"] for h in d["case"]["history"]] == ["NEW", "ACKNOWLEDGED", "RESOLVED"]
    for secret in ("Ayesha", "Siddiqui", "1234567", "Model Town", "Bilal", "her manager", three_reports[0].police_ref):
        assert secret not in r.text
    assert (await client.get("/api/oversight/reports/99")).status_code == 404


async def _decide(c, outcome, findings="Compared with the case history", report_id=1):
    return await c.post(f"/api/oversight/reports/{report_id}/outcome", json={"outcome": outcome, "findings": findings})


async def test_a_person_records_outcomes_and_every_step_is_kept(client, three_reports):
    await _login(client)
    assert (await _decide(client, "more_info", "Which officer called?")).json()["outcome"] == "more_info"
    d = (await _decide(client, "verified")).json()
    assert (d["outcome"], d["outcome_by"]) == ("verified", "oversight") and d["outcome_at"]
    assert [(e["action"], e["data"].get("findings")) for e in d["history"]] == [
        ("oversight.verified", "Compared with the case history"), ("oversight.more_info", "Which officer called?"),
        ("status.changed", None), ("status.changed", None)]
    assert (await client.get("/api/oversight/reports")).json()["waiting"] == 2


async def test_findings_are_required_and_outcomes_are_fixed(client, three_reports):
    await _login(client)
    assert (await _decide(client, "verified", "    ")).status_code == 422
    assert (await _decide(client, "pending")).status_code == 422
    assert (await _decide(client, "verified", report_id=99)).status_code == 404
    assert (await client.get("/api/oversight/reports/1")).json()["outcome"] == "pending"


async def test_an_authority_never_sees_what_oversight_found(client, three_reports):
    await _login(client)
    await _decide(client, "follow_up", "Officer never called her")
    client.headers["Authorization"] = f"Bearer {service.issue_token('officer')}"
    for path in ("/api/police/complaints", f"/api/police/complaints/{three_reports[0].police_ref}"):
        r = await client.get(path)
        assert r.status_code == 200 and "follow_up" not in r.text and "never called" not in r.text


async def test_the_audit_view_shows_changes_and_oversight_but_not_misuse_checks(client, three_reports):
    await audit.record("abuse.flagged", "AWZ-A", data={"signs": ["burst"]})
    await _login(client)
    await _decide(client, "verified")
    entries = (await client.get("/api/oversight/audit")).json()["entries"]
    assert [e["action"] for e in entries] == ["oversight.verified", "oversight.signed_in"] + ["status.changed"] * 3
    assert "abuse." not in (await client.get("/api/oversight/reports/1")).text


async def test_the_misuse_reviewer_does_not_see_oversight_records(client, three_reports):
    await audit.record("abuse.flagged", "AWZ-A", data={"signs": ["burst"]})
    await _login(client)
    await _decide(client, "follow_up")
    client.headers["Authorization"] = f"Bearer {review_api.issue_token('reviewer')}"
    assert [e["action"] for e in (await client.get("/api/review/audit")).json()["entries"]] == ["abuse.flagged"]
