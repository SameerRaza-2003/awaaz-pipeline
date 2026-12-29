import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.main import create_app

SAFE = {"POLICE_DEMO_PASSWORD": "a-long-office-pass", "OVERSIGHT_PASSWORD": "a-long-oversight-pass",
        "REVIEWER_PASSWORD": "a-long-review-pass", "POLICE_SERVICE_KEY": "a-long-service-key",
        "DATA_ENCRYPTION_KEY": "a-long-encryption-key"}


@pytest.fixture
def public(monkeypatch):
    def set_(**kw):
        for k, v in {**SAFE, "PUBLIC_DEPLOYMENT": "true", **kw}.items():
            monkeypatch.setenv(k.upper(), str(v))
        get_settings.cache_clear()

    return set_


def client(address="203.0.113.7"):
    app = create_app(with_lifespan=False)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(address, 4000)), base_url="http://t")


def test_a_public_server_refuses_to_start_with_demo_secrets(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEPLOYMENT", "true")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "")
    with pytest.raises(ValidationError) as e:
        Settings()
    msg = str(e.value)
    for name in ("POLICE_DEMO_PASSWORD", "OVERSIGHT_PASSWORD", "REVIEWER_PASSWORD", "DATA_ENCRYPTION_KEY"):
        assert name in msg
    assert "awaaz-demo" not in msg and "awaaz-oversight" not in msg  # names only, never the values


def test_a_public_server_starts_once_every_secret_is_changed(public):
    public()
    assert get_settings().public_deployment and get_settings().unsafe_for_public() == []


async def test_the_demo_reset_route_does_not_exist_on_a_public_server(public):
    async with client() as c:
        assert (await c.post("/api/demo/reset")).status_code != 404  # local demo: present
    public()
    async with client() as c:
        assert (await c.post("/api/demo/reset")).status_code == 404


async def test_spending_routes_are_limited_per_address_but_emergencies_never_are(public):
    public(limit_network=3)
    async with client() as c:
        sids = [(await c.post("/api/sessions", json={})).json()["session_id"] for _ in range(3)]
        refused = await c.post("/api/sessions", json={})
        assert refused.status_code == 429 and "emergency button" in refused.json()["detail"]
        # a new device id does not help, since the address is the same
        assert (await c.post("/api/sessions", json={}, headers={"X-Awaaz-Device": "z" * 32})).status_code == 429
        r = await c.post(f"/api/sessions/{sids[0]}/location", json={"lat": 31.5, "lng": 74.3})
        assert r.status_code != 429
    async with client("198.51.100.9") as other:  # another network is not affected
        assert (await other.post("/api/sessions", json={})).status_code == 200


async def test_sign_in_attempts_are_limited_per_address(public):
    public(limit_logins=2)
    async with client() as c:
        for _ in range(2):
            assert (await c.post("/api/police/login", json={"username": "officer", "password": "guess"})).status_code == 401
        assert (await c.post("/api/review/login", json={"username": "reviewer", "password": "guess"})).status_code == 429
        assert (await c.post("/api/auth/login", json={"username": "someone", "password": "guess"})).status_code == 429


async def test_local_servers_keep_no_address_limits(monkeypatch):
    monkeypatch.setenv("LIMIT_LOGINS", "1")
    get_settings.cache_clear()
    async with client() as c:
        for _ in range(3):
            assert (await c.post("/api/police/login", json={"username": "officer", "password": "guess"})).status_code == 401


async def test_the_hosted_frontend_and_its_previews_may_call_the_backend(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://awaaz.vercel.app")
    monkeypatch.setenv("CORS_ORIGIN_REGEX", r"https://awaaz(-[a-z0-9-]+)?\.vercel\.app")
    get_settings.cache_clear()
    async with client() as c:
        for origin, allowed in [("https://awaaz.vercel.app", True), ("https://awaaz-git-main-sameer.vercel.app", True),
                                ("https://evil.example", False), ("https://awaaz.vercel.app.evil.example", False)]:
            r = await c.options("/api/sessions", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
            assert (r.headers.get("access-control-allow-origin") == origin) is allowed, origin
