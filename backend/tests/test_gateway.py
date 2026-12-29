"""Model gateway: staff choose at runtime which model serves each task; choices are validated, saved and audited."""

import httpx
import pytest

from app import accounts, audit, config, gateway, llm
from app.config import get_settings
from app.main import create_app
from app.police import service


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(with_lifespan=False)), base_url="http://t") as c:
        yield c


async def _login(c):
    r = await c.post("/api/review/login", json={"username": "reviewer", "password": get_settings().reviewer_password})
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"


@pytest.fixture(autouse=True)
def no_probes(monkeypatch):
    async def offline(url):
        return None

    monkeypatch.setattr(gateway, "_probe", offline)


async def test_only_staff_can_see_or_change_the_gateway(client):
    for t in ["", "x.y", service.issue_token("officer"), accounts.issue_token("u_1")]:
        h = {"Authorization": f"Bearer {t}"}
        assert (await client.get("/api/gateway", headers=h)).status_code == 401
        assert (await client.put("/api/gateway", headers=h, json={"changes": {"pii_backend": "tagger"}})).status_code == 401
        assert (await client.post("/api/gateway/preset", headers=h, json={"name": "trained"})).status_code == 401
    assert get_settings().pii_backend == "regex"


async def test_a_change_applies_at_once_and_is_audited(client):
    await _login(client)
    r = await client.put("/api/gateway", json={"changes": {"pii_backend": "tagger", "classify_min_confidence": 0.8}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["values"]["pii_backend"] == "tagger" and body["defaults"]["pii_backend"] == "regex"
    assert set(body["overridden"]) == {"pii_backend", "classify_min_confidence"}
    assert get_settings().pii_backend == "tagger" and get_settings().classify_min_confidence == 0.8
    log = await audit.history(areas=("gateway",))
    assert {e["subject"] for e in log} == {"pii_backend", "classify_min_confidence"}
    assert all(e["actor"] == "reviewer" for e in log)


async def test_invalid_values_change_nothing(client):
    await _login(client)
    r = await client.put("/api/gateway", json={"changes": {"pii_backend": "tagger", "embedding_provider": "gpt-9",
                                                           "classify_min_confidence": 2, "local_llm_agents": "boss_agent",
                                                           "ml_server_url": "ftp://x", "outbound_mode": "live"}})
    assert r.status_code == 422
    errors = r.json()["detail"]["errors"]
    assert set(errors) == {"embedding_provider", "classify_min_confidence", "local_llm_agents", "ml_server_url", "outbound_mode"}
    assert get_settings().pii_backend == "regex"  # the valid change in the same request is not applied either
    assert get_settings().outbound_mode == "dry_run"  # only model routing is exposed, never other settings


async def test_emergency_agents_cannot_be_routed_locally(client):
    await _login(client)
    r = await client.put("/api/gateway", json={"changes": {"local_llm_agents": "alert_agent,intake_agent,location_agent"}})
    assert r.status_code == 200
    assert get_settings().local_llm_agents == "intake_agent"
    agents = {a["name"]: a for a in r.json()["agents"]}
    assert agents["intake_agent"]["local"] and not agents["alert_agent"]["local"] and agents["alert_agent"]["hosted_only"]
    assert not llm.is_local(llm.model_name_for("location_agent"))


async def test_reset_returns_to_the_env_value(client):
    await _login(client)
    await client.put("/api/gateway", json={"changes": {"drafting_backend": "local"}})
    r = await client.put("/api/gateway", json={"changes": {"drafting_backend": None}})
    assert r.json()["values"]["drafting_backend"] == "hosted" and r.json()["overridden"] == {}
    assert get_settings().drafting_backend == "hosted"


async def test_presets_and_server_address(client):
    await _login(client)
    r = await client.post("/api/gateway/preset", json={"name": "trained"})
    assert r.status_code == 200
    assert [p["name"] for p in r.json()["presets"] if p["active"]] == ["trained"]  # the page marks the preset in use
    s = get_settings()
    assert (s.pii_backend, s.classify_reports, s.embedding_provider, s.drafting_backend) == ("tagger", True, "local", "hosted")
    assert s.ml_server_url == "http://127.0.0.1:8100"  # the trained models need the server; the default port is filled in
    await client.post("/api/gateway/preset", json={"name": "original"})
    s = get_settings()
    assert (s.pii_backend, s.classify_reports, s.embedding_provider) == ("regex", False, "openrouter")
    await gateway.update({"matching_rerank": True}, "reviewer")  # one setting changed by hand: no preset is in use
    assert not any(p["active"] for p in (await client.get("/api/gateway")).json()["presets"])
    assert (await client.post("/api/gateway/preset", json={"name": "nope"})).status_code == 422


async def test_choices_survive_a_restart():
    await gateway.update({"embedding_provider": "local", "matching_rerank": True}, "reviewer")
    config.set_overrides({})  # a new process starts with .env only
    assert get_settings().embedding_provider == "hash"
    await gateway.load()
    assert get_settings().embedding_provider == "local" and get_settings().matching_rerank is True


async def test_status_lists_every_control_and_provider(client):
    await _login(client)
    body = (await client.get("/api/gateway")).json()
    assert [c["key"] for c in body["controls"]] == [c.key for c in gateway.CONTROLS]
    assert set(body["providers"]) == {"hosted", "ml", "ollama"} and body["providers"]["hosted"]["ready"] is False
    assert {p["name"] for p in body["presets"]} == {"original", "trained", "private"}
    assert len(body["agents"]) == len(gateway.AGENTS)


async def test_healthz_reports_the_live_ai_setup(client):
    await _login(client)
    assert (await client.get("/healthz")).json()["ai_setup"]["pii_backend"] == "regex"
    await client.post("/api/gateway/preset", json={"name": "trained"})
    setup = (await client.get("/healthz")).json()["ai_setup"]
    assert setup == {"pii_backend": "tagger", "drafting_backend": "hosted", "classify_reports": True,
                     "embedding_provider": "local", "trained_models": True}
