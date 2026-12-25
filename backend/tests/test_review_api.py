import httpx
import pytest

from app import accounts, audit
from app.config import get_settings
from app.main import create_app
from app.police import service
from app.workflows import escalation

from .helpers import Scripts
from .test_abuse_review import job_state, model_on, says, submit  # noqa: F401 - model_on is an autouse fixture
from .test_escalation import _clock, _news, _police_ref


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(with_lifespan=False)), base_url="http://t") as c:
        yield c


async def _login(c):
    r = await c.post("/api/review/login", json={"username": "reviewer", "password": get_settings().reviewer_password})
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"


async def _flagged(monkeypatch, *, overdue=True):
    s = Scripts().install()
    says(s, True, ["flooding"])
    _, ref = await submit(monkeypatch, s)
    if overdue:
        _clock(monkeypatch, 25)
        await escalation.tick()
    return ref


async def _decide(c, ref, decision, reason="Checked the submission pattern"):
    return await c.post(f"/api/review/cases/{ref}/decision", json={"decision": decision, "reason": reason})


async def test_only_the_reviewer_can_enter(client):
    tokens = ["", "x.y", ".", service.issue_token("officer"), service.issue_token("reviewer"), accounts.issue_token("u_1")]
    for t in tokens:
        for path in ("/api/review/cases", "/api/review/cases/AWZ-1", "/api/review/audit"):
            assert (await client.get(path, headers={"Authorization": f"Bearer {t}"})).status_code == 401, (t, path)
        assert (await client.post("/api/review/cases/AWZ-1/decision", headers={"Authorization": f"Bearer {t}"},
                                  json={"decision": "clear", "reason": "let me in"})).status_code == 401
    for u, p in (("officer", "awaaz-demo"), ("reviewer", "nope"), ("réviewer", "x")):
        assert (await client.post("/api/review/login", json={"username": u, "password": p})).status_code == 401
    # and the reviewer's login opens nothing on the authorities' side
    await _login(client)
    assert (await client.get("/api/police/complaints")).status_code == 401


async def test_empty_reviewer_account_disables_the_login(client, monkeypatch):
    monkeypatch.setenv("REVIEWER_USER", "")
    get_settings.cache_clear()
    assert (await client.post("/api/review/login", json={"username": "", "password": "awaaz-review"})).status_code == 401


async def test_clearing_a_held_case_sends_it_to_the_press(client, monkeypatch):
    ref = await _flagged(monkeypatch)
    await _login(client)
    listed = (await client.get("/api/review/cases")).json()["cases"]
    assert [(c["public_ref"], c["state"], c["press_waiting"]) for c in listed] == [(ref, "open", True)]
    r = await _decide(client, ref, "clear", "Shared help desk, separate incidents")
    assert r.status_code == 200 and r.json()["state"] == "cleared"
    await escalation.tick()
    assert len(await _news(ref)) == 3 and await job_state(ref) == "done"
    entry = (await audit.history(ref))[0]
    assert (entry["action"], entry["actor"], entry["data"]) == ("abuse.review_clear", "reviewer", {"reason": "Shared help desk, separate incidents"})
    assert (await _decide(client, ref, "hold")).status_code == 409


async def test_keep_holding_then_clear(client, monkeypatch):
    ref = await _flagged(monkeypatch)
    await _login(client)
    assert (await _decide(client, ref, "hold")).json()["state"] == "held"
    assert await escalation.tick() == 0 and await _news(ref) == []
    await _decide(client, ref, "clear")
    await escalation.tick()
    assert len(await _news(ref)) == 3
    assert [e["action"] for e in await audit.history(ref)] == ["abuse.review_clear", "abuse.review_hold", "abuse.held", "abuse.flagged"]


async def test_clearing_early_does_not_send_early(client, monkeypatch):
    ref = await _flagged(monkeypatch, overdue=False)
    await _login(client)
    await _decide(client, ref, "clear")
    assert await escalation.tick() == 0 and await _news(ref) == []
    _clock(monkeypatch, 25)
    await escalation.tick()  # a person decided, so the model is not asked again
    assert len(await _news(ref)) == 3


async def test_clearing_never_overrules_the_other_guards(client, monkeypatch):
    ref = await _flagged(monkeypatch)
    await _login(client)
    await service.update_status(await _police_ref(ref), "RESOLVED", None, "officer")
    await _decide(client, ref, "clear")
    await escalation.tick()
    assert await _news(ref) == []


async def test_a_reason_is_required_and_unknown_cases_are_404(client, monkeypatch):
    ref = await _flagged(monkeypatch, overdue=False)
    await _login(client)
    assert (await _decide(client, ref, "clear", "    ")).status_code == 422
    assert (await _decide(client, "AWZ-NOPE", "clear")).status_code == 404
    assert (await client.get("/api/review/cases/AWZ-NOPE")).status_code == 404


async def test_reviewer_sees_the_pattern_but_no_identity(client, monkeypatch):
    ref = await _flagged(monkeypatch)
    await _login(client)
    r = await client.get(f"/api/review/cases/{ref}")
    d = r.json()
    assert d["signs"] == ["flooding"] and d["facts"] and d["public_text"] and d["linked"] == []
    for secret in ("Ayesha", "Bilal", "Zenith", "1234567", await _police_ref(ref)):
        assert secret not in r.text
    assert [e["subject"] for e in (await client.get("/api/review/audit")).json()["entries"]] == [ref, ref]
