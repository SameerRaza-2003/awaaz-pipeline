import httpx
import pytest

from app import accounts, audit
from app.api import oversight
from app.api import review as review_api
from app.config import get_settings
from app.main import create_app
from app.police import service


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
