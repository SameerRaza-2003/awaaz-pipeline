"""Model gateway: choose, while the app runs, which model serves each AI task.

Every task already has a setting (.env). The gateway lets staff change those settings at runtime: hosted LLM
or local LLM per agent, regex or the trained tagger for privacy, hosted or local drafting, the trained
classifier, the embedding model for matching, the reranker. A change is validated, saved in the database,
applied at once through config.set_overrides (every get_settings() caller follows it), and written to the
audit log. .env stays the default; resetting a value removes the override.

The emergency agents (location, alert) are never routed to the local LLM, whatever is chosen here
(llm.HOSTED_ONLY): the local model failed exactly those tool calls on the agent evaluation.
"""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

import httpx
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import String, Text, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from app import audit, config, embeddings, llm
from app.db import Base, SessionLocal, TZDateTime, utcnow

AGENTS = ["intake_agent", "drafting_agent", "privacy_guard", "matching_agent", "misuse_agent", "police_dispatch_agent",
          "police_status_agent", "gmail_agent_communities", "gmail_agent_news", "location_agent", "alert_agent"]


@dataclass
class Option:
    value: Any
    label: str
    note: str = ""  # what we measured for this choice, shown next to it


@dataclass
class Control:
    key: str
    group: str
    label: str
    kind: str  # text | choice | bool | number | agents
    help: str = ""
    options: list[Option] = field(default_factory=list)
    needs: str = ""  # hosted | ml | ollama: the provider this control relies on when switched on
    minimum: float | None = None
    maximum: float | None = None


# Measured by evals/compare_models.py on the same 27 tool checks x 2, 57 privacy cases and 18 dialogues.
HOSTED_SUGGESTIONS = [
    Option("deepseek/deepseek-v4.1-flash", "deepseek-v4.1-flash (recommended)",
           "Best on every task: tools 100%, privacy 98%, intake 100%; p95 21 s; $7.38 per 1,000 reports."),
    Option("google/gemma-4-31b-it", "gemma-4-31b-it (cheapest eligible, open weights)",
           "Tools 92%, privacy 95%, intake 94%; fastest, p95 7.8 s; $6.46 per 1,000 reports."),
    Option("deepseek/deepseek-v4-flash", "deepseek-v4-flash (previous default)",
           "Alert agent missed its emergency deadline; intake 56%; $5.62 per 1,000 reports."),
]

CONTROLS: list[Control] = [
    Control("model_default", "agents", "Hosted model", "text",
            "OpenRouter model id used by every agent that runs hosted. Suggestions come from the model comparison "
            "(docs/MODEL_SELECTION.md); any OpenRouter model id works.",
            HOSTED_SUGGESTIONS, needs="hosted"),
    Control("model_drafting", "agents", "Hosted drafting model", "text",
            "Optional separate model for the Drafting Agent. Empty uses the hosted model above.", needs="hosted"),
    Control("local_llm_model", "agents", "Local model", "text", "Ollama model used by agents routed locally.", needs="ollama"),
    Control("local_llm_agents", "agents", "Agents on the local model", "agents",
            "Agents listed here run on the local model, so their prompts never leave this machine.", needs="ollama"),
    Control("ml_server_url", "trained", "Trained-model server", "text",
            "Address of the local ML server (ml/awaazbench/serve.py). Empty turns every trained model off.", needs="ml"),
    Control("pii_backend", "privacy", "Finding identifying details", "choice",
            "Which detector extracts names, numbers and places from the report before the public text is checked.",
            [Option("regex", "Regex scanner", "Original. Misses 85.1% of identifiers on the test set."),
             Option("tagger", "Trained tagger (local)", "Misses 7.9%. The report is not sent to a hosted model for this step."),
             Option("hybrid", "Trained tagger + hosted LLM", "Both detectors; the report is sent to the hosted model too.")],
            needs="ml"),
    Control("privacy_llm_review", "privacy", "LLM second read of the public text", "bool",
            "An LLM reviews the public summary after the scanner and tagger. Runs on the hosted model unless "
            "privacy_guard is routed locally."),
    Control("drafting_backend", "drafting", "Writing the public summary", "choice", "",
            [Option("hosted", "Drafting Agent (hosted LLM)", "Original. Leaves 15.5% of identifiers; judge faithfulness 3.32 / 5."),
             Option("local", "Trained rewriter (local)", "Leaves 1.7% of identifiers; judge faithfulness 2.92 / 5. The story stays on this machine.")],
            needs="ml"),
    Control("classify_reports", "classifier", "Fill harassment type and urgency with the trained classifier", "bool",
            "Fills the type when intake left it as \"other\". Real SafeCity stories: macro-F1 0.80 against 0.68 for TF-IDF.",
            needs="ml"),
    Control("classify_min_confidence", "classifier", "Minimum confidence to fill the type", "number",
            "0.90 was chosen on real dev stories: 94.5% accurate on real test stories, 95.4% of reports filled.",
            minimum=0.5, maximum=0.99),
    Control("embedding_provider", "matching", "Matching and duplicate model", "choice", "",
            [Option("openrouter", "bge-m3 (hosted)", "Original. Matching nDCG@5 0.42; duplicate ROC-AUC 0.935."),
             Option("local", "Fine-tuned encoders (local)", "Matching nDCG@5 0.81; duplicate ROC-AUC 0.983."),
             Option("fastembed", "MiniLM (local, not fine-tuned)", "Matching nDCG@5 0.27."),
             Option("hash", "Hashing (offline fallback)", "Matching nDCG@5 0.31.")]),
    Control("matching_rerank", "matching", "Rerank communities with the trained cross-encoder", "bool",
            "Selection F1 0.756 → 0.936 on known communities; no gain on communities it never saw.", needs="ml"),
]
BY_KEY = {c.key: c for c in CONTROLS}

PRESETS: dict[str, dict[str, Any]] = {
    "original": {"pii_backend": "regex", "privacy_llm_review": True, "drafting_backend": "hosted", "classify_reports": False,
                 "embedding_provider": "openrouter", "matching_rerank": False, "local_llm_agents": ""},
    "trained": {"pii_backend": "tagger", "privacy_llm_review": True, "drafting_backend": "hosted", "classify_reports": True,
                "embedding_provider": "local", "matching_rerank": False, "local_llm_agents": ""},
    "private": {"pii_backend": "tagger", "privacy_llm_review": True, "drafting_backend": "local", "classify_reports": True,
                "embedding_provider": "local", "matching_rerank": False,
                "local_llm_agents": "intake_agent,privacy_guard,misuse_agent"},
}
PRESET_INFO = {
    "original": ("Original", "Everything as before this work: hosted LLM agents, regex privacy scanner, hosted embeddings."),
    "trained": ("Trained models", "Recommended. Trained tagger, classifier and matching encoders; agents and drafting stay hosted."),
    "private": ("Private", "Keeps the survivor's story on this machine where possible: local tagger, local rewriter, and "
                "intake, privacy and misuse agents on the local LLM. Slower; the local LLM is less reliable."),
}


class GatewaySetting(Base):
    __tablename__ = "gateway_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value_json: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[str] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, onupdate=utcnow)


class GatewayError(ValueError):
    def __init__(self, errors: dict[str, str]):
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors


def validate(key: str, value: Any) -> Any:
    """The value converted to the setting's type, or ValueError with a message for the page."""
    c = BY_KEY.get(key)
    if c is None:
        raise ValueError("not a gateway setting")
    try:
        v = TypeAdapter(config.Settings.model_fields[key].annotation).validate_python(value)
    except ValidationError as e:
        raise ValueError(e.errors()[0]["msg"]) from None
    if c.kind == "choice" and v not in [o.value for o in c.options]:
        raise ValueError("choose one of the listed options")
    if c.kind == "number" and not (c.minimum <= v <= c.maximum):
        raise ValueError(f"must be between {c.minimum} and {c.maximum}")
    if c.kind == "agents":
        names = [a.strip() for a in v.split(",") if a.strip()]
        unknown = [a for a in names if a not in AGENTS]
        if unknown:
            raise ValueError(f"unknown agent: {', '.join(unknown)}")
        v = ",".join(a for a in AGENTS if a in names and a not in llm.HOSTED_ONLY)
    if c.kind == "text":
        v = v.strip()
        if key == "model_default" and not v:
            raise ValueError("a hosted model is required")
        if key == "ml_server_url" and v and not v.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
    return v


async def _rows() -> dict[str, GatewaySetting]:
    async with SessionLocal() as db:
        return {r.key: r for r in (await db.scalars(select(GatewaySetting))).all()}


def _apply(values: dict[str, Any]) -> None:
    config.set_overrides(values)
    embeddings.reset_provider()  # community vectors are recomputed for a new provider (similarity.py)


async def load() -> None:
    """Apply the saved choices at startup. A saved value that no longer validates is skipped."""
    values = {}
    for key, row in (await _rows()).items():
        try:
            values[key] = validate(key, json.loads(row.value_json))
        except ValueError:
            continue
    _apply(values)


async def update(changes: dict[str, Any], actor: str) -> None:
    """Apply several changes at once. None resets a value to its .env default. Nothing changes if any value is invalid."""
    clean, errors = {}, {}
    for key, value in changes.items():
        try:
            clean[key] = None if value is None else validate(key, value)
        except ValueError as e:
            errors[key] = str(e)
    if errors:
        raise GatewayError(errors)
    env = config.env_settings()
    before = config.get_settings()
    async with SessionLocal() as db:
        for key, value in clean.items():
            await db.execute(delete(GatewaySetting).where(GatewaySetting.key == key))
            if value is not None and value != getattr(env, key):
                db.add(GatewaySetting(key=key, value_json=json.dumps(value), updated_by=actor))
            old, new = getattr(before, key), (getattr(env, key) if value is None else value)
            if old != new:
                audit.add(db, "gateway.changed", key, actor=actor, data={"from": old, "to": new, "reset": value is None})
        await db.commit()
    await load()


async def apply_preset(name: str, actor: str) -> None:
    if name not in PRESETS:
        raise GatewayError({"preset": "unknown preset"})
    changes = dict(PRESETS[name])
    s = config.get_settings()
    needs_ml = (changes.get("pii_backend") in ("tagger", "hybrid") or changes.get("drafting_backend") == "local"
                or changes.get("classify_reports") or changes.get("embedding_provider") == "local")
    if needs_ml and not s.ml_server_url:  # the trained models need the server address; use the default port
        changes["ml_server_url"] = "http://127.0.0.1:8100"
    await update(changes, actor)


async def _probe(url: str) -> dict[str, Any] | None:
    try:
        async with httpx.AsyncClient(timeout=2.0) as c:
            r = await c.get(url)
            return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


async def providers() -> dict[str, Any]:
    s = config.get_settings()
    ml = await _probe(s.ml_server_url.rstrip("/") + "/health") if s.ml_server_url else None
    ollama = await _probe(s.local_llm_base_url.rstrip("/") + "/models")
    return {
        "hosted": {"ready": bool(s.openrouter_api_key), "detail": "API key set" if s.openrouter_api_key else "OPENROUTER_API_KEY is not set"},
        "ml": {"ready": ml is not None, "configured": bool(s.ml_server_url),
               "models": (ml or {}).get("configured", []), "url": s.ml_server_url},
        "ollama": {"ready": ollama is not None, "url": s.local_llm_base_url,
                   "models": [m.get("id") for m in (ollama or {}).get("data", []) if m.get("id")]},
    }


async def status() -> dict[str, Any]:
    env, s = config.env_settings(), config.get_settings()
    rows = await _rows()
    return {
        "controls": [asdict(c) for c in CONTROLS],
        "values": {c.key: getattr(s, c.key) for c in CONTROLS},
        "defaults": {c.key: getattr(env, c.key) for c in CONTROLS},
        "overridden": {k: {"by": r.updated_by, "at": r.updated_at.isoformat()} for k, r in rows.items() if k in BY_KEY},
        "agents": [{"name": a, "model": llm.model_name_for(a), "local": llm.is_local(llm.model_name_for(a)),
                    "hosted_only": a in llm.HOSTED_ONLY} for a in AGENTS],
        # A preset is "active" while every setting it touches still has its value, so the page can say which is in use.
        "presets": [{"name": k, "label": v[0], "description": v[1], "active": all(getattr(s, key) == val for key, val in PRESETS[k].items())}
                    for k, v in PRESET_INFO.items()],
        "providers": await providers(),
        "history": await audit.history(areas=("gateway",), limit=50),
    }
