import os

import pytest

os.environ.setdefault("OUTBOUND_MODE", "dry_run")
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["EMBEDDING_PROVIDER"] = "hash"


@pytest.fixture(autouse=True)
async def fresh_env(tmp_path, monkeypatch):
    from app import config, crypto, db, gateway, llm, outbound  # noqa: F401 - gateway registers its table
    from app.config import get_settings
    from app.oversight import reports  # noqa: F401 - registers its table
    from app.police import db as police_db

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OUTBOUND_MODE", "dry_run")
    monkeypatch.setenv("SCHEDULER_POLL_S", "0.2")
    monkeypatch.setenv("GEOCODER", "nominatim")
    monkeypatch.setenv("PRIVACY_LLM_REVIEW", "false")
    monkeypatch.setenv("MISUSE_MODEL_REVIEW", "false")  # tests of the safeguards switch it on
    monkeypatch.setenv("DEFAULT_DISCORD_WEBHOOK", "")
    monkeypatch.setenv("NEWS_AGENCY_EMAIL", "")  # tests use the seeded agencies
    monkeypatch.setenv("COMMUNITY_EMAIL_BASE", "")
    monkeypatch.setenv("NEWS_EMAIL_BASE", "")
    monkeypatch.setenv("DEFAULT_TRUSTED_CONTACT", "")
    # Tests never depend on the developer's local .env provider setup.
    for k, v in {"SMS_PROVIDER": "twilio", "CALL_PROVIDER": "twilio", "SMS_ALSO_WHATSAPP": "false", "MACRODROID_URL": "", "MACRODROID_CALL_URL": "",
                 "TWILIO_ACCOUNT_SID": "", "TWILIO_AUTH_TOKEN": "", "TWILIO_FROM_NUMBER": "", "OUTBOUND_ALLOWLIST": "",
                 "POLICE_DEMO_USER": "officer", "POLICE_DEMO_PASSWORD": "awaaz-demo", "POLICE_OFFICE": "Central Office", "POLICE_EXTRA_ACCOUNTS": "",
                 "OVERSIGHT_USER": "oversight", "OVERSIGHT_PASSWORD": "awaaz-oversight", "OVERSIGHT_EXTRA_ACCOUNTS": "",
                 "HIGHER_AUTHORITY_EMAILS": "", "PUBLIC_DEPLOYMENT": "false", "REVIEWER_USER": "reviewer", "REVIEWER_PASSWORD": "awaaz-review"}.items():
        monkeypatch.setenv(k, v)
    config.set_overrides({})  # gateway choices are process state; no test inherits another's
    crypto.reset()

    def _no_network(*a, **k):
        raise AssertionError("network provider must not be used in this test")

    monkeypatch.setattr(outbound, "sms_provider_factory", _no_network)
    monkeypatch.setattr(outbound, "email_sender_factory", _no_network)
    monkeypatch.setattr(outbound, "discord_sender_factory", _no_network)
    monkeypatch.setattr(outbound, "call_provider_factory", _no_network)
    monkeypatch.setattr(outbound, "sms_sender_factory", _no_network)

    from app.tools import maps

    async def _no_geocode(lat, lng):
        return {"address": None, "reason": "geocoding disabled in tests"}

    monkeypatch.setattr(maps, "_nominatim", _no_geocode)
    monkeypatch.setattr(maps, "_google", _no_geocode)

    await db.init_db()
    await police_db.init_police_db()
    yield
    llm.set_model_override(None)
    config.set_overrides({})
    await db.close_db()
    await police_db.close_police_db()
    get_settings.cache_clear()
