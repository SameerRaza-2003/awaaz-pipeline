import asyncio
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app import db, gateway, llm
from app.api import accounts as accounts_api
from app.api import gateway as gateway_api
from app.api import oversight as oversight_api
from app.api import report as report_api
from app.api import review as review_api
from app.api import sessions as sessions_api
from app.config import get_settings
from app.police import db as police_db
from app.police.routes import router as police_router
from app.workflows import escalation


async def _seed_if_empty() -> None:
    from app.seed import seed

    async with db.SessionLocal() as s:
        count = await s.scalar(select(func.count()).select_from(db.Community))
    if not count:
        await seed()
    else:
        from app.seed import sync_emails

        await sync_emails()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_db()
    await police_db.init_police_db()
    await gateway.load()  # runtime model choices saved from the gateway page
    if get_settings().openrouter_api_key:
        await llm.load_pricing()
    await _seed_if_empty()
    stop = asyncio.Event()
    scheduler = asyncio.create_task(escalation.scheduler_loop(stop))
    yield
    stop.set()
    escalation.wake()
    scheduler.cancel()
    await police_db.close_police_db()
    await db.close_db()


def create_app(with_lifespan: bool = True) -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Awaaz", lifespan=lifespan if with_lifespan else None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(accounts_api.router)
    app.include_router(sessions_api.router)
    app.include_router(report_api.router)
    app.include_router(report_api.demo_router())
    app.include_router(police_router)
    app.include_router(review_api.router)
    app.include_router(oversight_api.router)
    app.include_router(gateway_api.router)

    @app.get("/healthz")
    async def healthz():
        s = get_settings()
        return {
            "ok": True,
            "outbound_mode": s.outbound_mode,
            "call_provider": s.call_provider,
            "alert_authorities": s.alert_authorities,
            "llm_configured": bool(s.openrouter_api_key) or llm.is_local(s.model_default) or bool(s.local_llm_agents),
            "local_llm_agents": s.local_llm_agents,
            "model_default": s.model_default,
            "model_drafting": s.drafting_model,
            "demo_routes": s.enable_demo_routes,
            "escalation_delay_seconds": s.escalation_delay_seconds,
            "match_threshold": s.match_threshold,
            # which models serve each task right now (chosen in .env or live in the model gateway)
            "ai_setup": {"pii_backend": s.pii_backend, "drafting_backend": s.drafting_backend,
                         "classify_reports": s.classify_reports, "embedding_provider": s.embedding_provider,
                         "trained_models": bool(s.ml_server_url)},
            # Shown on the judges' guide. Only in demo mode, and the number is masked.
            "demo": _demo_info(s) if s.enable_demo_routes else None,
        }

    def _demo_info(s):
        digits = re.sub(r"\D", "", s.default_trusted_contact)
        masked = f"+{digits[:2]} ••• •••{digits[-4:]}" if len(digits) > 6 else None
        return {
            "default_contact": masked,
            "default_discord": bool(s.default_discord_webhook),
            "sms_provider": s.sms_provider,
            "call_provider": s.call_provider,
            "email_configured": bool(s.smtp_user and s.smtp_app_password),
        }

    @app.get("/api/costs")
    async def costs():
        async with db.SessionLocal() as s:
            row = (
                await s.execute(
                    select(
                        func.count(db.AgentRun.id),
                        func.coalesce(func.sum(db.AgentRun.tokens_in), 0),
                        func.coalesce(func.sum(db.AgentRun.tokens_out), 0),
                        func.coalesce(func.sum(db.AgentRun.cost_usd), 0.0),
                    )
                )
            ).one()
        return {"runs": row[0], "tokens_in": row[1], "tokens_out": row[2], "cost_usd": round(row[3], 6)}

    return app


app = create_app()
