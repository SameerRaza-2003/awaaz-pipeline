from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.staff import StaffAccount, build_accounts

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # a bad setting must not print the passwords next to it
    )

    outbound_mode: Literal["dry_run", "sandbox", "live"] = "dry_run"
    outbound_allowlist: str = ""
    alert_authorities: bool = False
    authority_number: str = ""
    news_agency_email: str = ""  # when set, news escalation goes to this inbox instead of the seeded agencies
    authority_email: str = ""  # demo authority inbox for the social-media-post version; falls back to the reply-to / SMTP address
    default_trusted_contact: str = ""
    default_discord_webhook: str = ""  # used when a session has not set its own trusted contact webhook

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    model_default: str = "deepseek/deepseek-v4.1-flash"  # chosen by evals/compare_models.py, see docs/MODEL_SELECTION.md
    model_drafting: str = ""
    embedding_provider: Literal["local", "openrouter", "fastembed", "hash"] = "openrouter"
    embedding_model: str = "baai/bge-m3"
    match_threshold: float = 0.50
    match_margin: float = 0.05  # also keep only communities within this distance of the best score (0 = off)
    match_threshold_hash: float = 0.2  # the offline hashing embedder scores lower
    match_top_k: int = 5
    privacy_llm_review: bool = True  # LLM identifier extraction + second-read review on top of the scanner

    # Local LLM for the agents (Ollama's OpenAI-compatible API). A model id "local:<name>" in MODEL_DEFAULT /
    # MODEL_DRAFTING goes to this server; LOCAL_LLM_AGENTS routes only the listed agents ("*" = all).
    local_llm_base_url: str = "http://127.0.0.1:11434/v1"
    local_llm_model: str = "hf.co/Qwen/Qwen3-14B-GGUF:Q5_K_M"
    local_llm_agents: str = ""  # e.g. "intake_agent,drafting_agent,privacy_guard" keeps the survivor's words local

    # Local ML server (ml/awaazbench/serve.py). Empty URL = every model below is off.
    ml_server_url: str = ""
    ml_timeout_s: float = 20.0
    # regex: scanner only | tagger: local tagger instead of the hosted extraction | hybrid: tagger + hosted extraction
    pii_backend: Literal["regex", "tagger", "hybrid"] = "regex"
    # hosted: Drafting Agent on the hosted model | local: police text from the record, public text from the local rewriter
    drafting_backend: Literal["hosted", "local"] = "hosted"
    classify_reports: bool = False  # fill harassment type / urgency with the local classifier when intake did not
    classify_min_confidence: float = 0.90  # ml/scripts/calibrate_classifier.py: 93.6% accurate on real SafeCity dev, 94% coverage
    match_threshold_local: float = 0.55  # dev-tuned for models/match-e5-ft (ml/results/matching/match_match-e5-ft.json)
    matching_rerank: bool = False  # rerank the top communities with the local cross-encoder
    match_threshold_rerank: float = 0.72  # dev-tuned for models/rerank-ft (ml/results/matching/match_rerank-ft.json)
    duplicate_threshold_local: float = 0.61  # dev-tuned for models/dup-e5-ft (ml/results/matching/dupes_dup-e5-ft.json)

    call_provider: Literal["twilio", "macrodroid"] = "twilio"
    sms_provider: Literal["twilio", "macrodroid"] = "twilio"
    # MacroDroid on a spare Android phone places the call. Either the device link + trigger identifier,
    # or the full trigger URL in macrodroid_call_url.
    macrodroid_url: str = ""  # https://trigger.macrodroid.com/<device-id>/
    macrodroid_call_id: str = "awaaz_call"
    macrodroid_call_url: str = ""
    macrodroid_sms_id: str = "awaaz_sms"
    # The SMS macro may also send WhatsApp, which needs the phone's screen. A call placed right after would take the
    # screen over, so the call waits this long after the last text to the same phone (texts always go first).
    macrodroid_call_gap_s: float = 12.0
    sms_also_whatsapp: bool = False  # the MacroDroid SMS macro also sends the text on WhatsApp; the app then says so

    @property
    def whatsapp_with_sms(self) -> bool:
        return self.sms_also_whatsapp and self.sms_provider == "macrodroid"

    @property
    def macrodroid_sms_endpoint(self) -> str:
        if self.macrodroid_url.strip() and self.macrodroid_sms_id.strip():
            return self.macrodroid_url.strip().rstrip("/") + "/" + self.macrodroid_sms_id.strip().strip("/")
        return ""

    @property
    def macrodroid_call_endpoint(self) -> str:
        if self.macrodroid_call_url.strip():
            return self.macrodroid_call_url.strip()
        if self.macrodroid_url.strip() and self.macrodroid_call_id.strip():
            return self.macrodroid_url.strip().rstrip("/") + "/" + self.macrodroid_call_id.strip().strip("/")
        return ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    google_maps_api_key: str = ""
    geocoder: Literal["nominatim", "google"] = "nominatim"
    nominatim_email: str = ""  # sent in the User-Agent, as the OpenStreetMap usage policy asks

    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_app_password: str = ""
    email_from_name: str = "Awaaz"
    email_reply_to: str = ""

    escalation_delay_seconds: int = 86400
    addressed_statuses: str = "IN_PROGRESS,RESOLVED,REJECTED"
    agent_timeout_s: float = 45
    agent_max_retries: int = 2
    tracking_interval_s: int = 120
    tracking_max_updates: int = 10
    purge_transcript: bool = True
    scheduler_poll_s: float = 30

    # Abuse safeguards: rate limits per device and per trusted contact (0 = off).
    limit_report_starts: int = 10
    limit_report_submissions: int = 5
    limit_report_window_s: int = 86400
    limit_messages: int = 120
    limit_message_window_s: int = 3600
    limit_contact_tests: int = 3
    limit_contact_window_s: int = 3600
    limit_contact_calls: int = 4  # automated calls to one contact; texts and Discord alerts are never limited
    limit_contact_calls_window_s: int = 1800
    # Reports of the same event: same area, submitted within the window, nearly the same story (see evals/misuse_eval.py).
    duplicate_window_h: int = 168
    duplicate_threshold: float = 0.84
    duplicate_threshold_hash: float = 0.45  # used with the offline hashing embedder
    misuse_model_review: bool = True  # the Misuse Agent decides which cases a person should look at before the press
    misuse_private_guidance: str = ""  # extra patterns for the Misuse Agent, kept out of the repository
    reviewer_user: str = "reviewer"  # the person who clears or keeps holding flagged cases; an empty value disables the login
    reviewer_password: str = "awaaz-review"
    abuse_retention_days: int = 30  # after this, device links and narrative fingerprints are erased

    data_encryption_key: str = ""
    police_service_key: str = "dev-police-service-key"
    police_demo_user: str = "officer"
    police_demo_password: str = "awaaz-demo"
    police_office: str = "Central Complaints Office"  # the office behind the demo login, named in status reports
    police_extra_accounts: str = ""  # more offices, as JSON: [{"username": "...", "password": "...", "office": "..."}]
    # Higher authorities check what the offices do, so their accounts are never shared with an office.
    oversight_user: str = "oversight"  # an empty value disables this login
    oversight_password: str = "awaaz-oversight"
    oversight_extra_accounts: str = ""  # same JSON format as above
    higher_authority_emails: str = ""  # comma-separated; each address gets its own copy of every status report
    enable_demo_routes: bool = True
    default_country: str = "PK"
    seed_email_base: str = ""
    # Inboxes for the demo organisations. Each group gets its own plus-address (you+community1@...), so every email
    # lands in this one inbox while the one-email-per-recipient rule still holds. Fall back to SEED_EMAIL_BASE.
    community_email_base: str = ""
    news_email_base: str = ""
    police_api_url: str = ""  # empty = call the in-process police service over ASGI

    data_dir: Path = ROOT / "backend" / "data"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cors_origin_regex: str = ""  # e.g. https://awaaz(-[a-z0-9-]+)?\.vercel\.app also admits the Vercel preview builds
    # True when the backend is reachable from the internet (docs/DEPLOYMENT.md). The server then refuses to start
    # with demo passwords or keys, and the demo reset route is switched off.
    public_deployment: bool = False
    # Requests per client address to the routes that spend model credit or create records. A backstop under the
    # per-device limits, which a script can dodge by sending a new device id each time. Never applies to emergencies.
    limit_network: int = 300
    limit_network_window_s: int = 3600
    limit_logins: int = 20  # sign-in attempts per client address, on a public deployment only
    limit_login_window_s: int = 900

    @field_validator("model_drafting")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @model_validator(mode="after")
    def _separate_staff(self):
        if any(not a.office.strip() for a in self.police_accounts.values()):
            raise ValueError("every authority account needs an office name")
        if {u.casefold() for u in self.police_accounts} & {u.casefold() for u in self.oversight_accounts}:
            raise ValueError("a higher authority account cannot share a username with an authority account")
        if self.public_deployment and (unsafe := self.unsafe_for_public()):
            raise ValueError("PUBLIC_DEPLOYMENT is on, so these must be changed first: " + ", ".join(unsafe))
        return self

    def unsafe_for_public(self) -> list[str]:
        """Names of the settings still at a value anyone can read in this repository (values are never shown)."""
        fields = type(self).model_fields
        unsafe = [name.upper() for name in ("police_demo_password", "oversight_password", "reviewer_password", "police_service_key")
                  if getattr(self, name) and getattr(self, name) == fields[name].default]
        if not self.data_encryption_key.strip():
            unsafe.append("DATA_ENCRYPTION_KEY")
        return unsafe

    @property
    def police_accounts(self) -> dict[str, StaffAccount]:
        return build_accounts(self.police_demo_user, self.police_demo_password, self.police_office, self.police_extra_accounts)

    @property
    def oversight_accounts(self) -> dict[str, StaffAccount]:
        return build_accounts(self.oversight_user, self.oversight_password, "", self.oversight_extra_accounts)

    @property
    def higher_authority_recipients(self) -> list[str]:
        """Not added to the allowlist automatically: in sandbox mode it must be listed like anyone else."""
        return list(dict.fromkeys(normalize_recipient(x) for x in self.higher_authority_emails.split(",") if x.strip()))

    @property
    def drafting_model(self) -> str:
        return self.model_drafting or self.model_default

    @property
    def allowlist(self) -> set[str]:
        listed = {normalize_recipient(x) for x in self.outbound_allowlist.split(",") if x.strip()}
        extra = {self.authority_recipient} if self.authority_recipient else set()
        if self.news_agency_email.strip():
            extra.add(normalize_recipient(self.news_agency_email))
        return listed | extra

    @property
    def authority_recipient(self) -> str:
        addr = self.authority_email or self.email_reply_to or self.smtp_user
        return normalize_recipient(addr) if addr else ""

    @property
    def addressed_set(self) -> set[str]:
        return {s.strip().upper() for s in self.addressed_statuses.split(",") if s.strip()}

    @property
    def awaaz_db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.data_dir / 'awaaz.db'}"

    @property
    def police_db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.data_dir / 'police.db'}"


def normalize_phone(value: str, country: str | None = None) -> str | None:
    """Any common way of writing a number (03001234567, 0092 300..., +92 300...) -> E.164, using the
    person's country for local formats. None if it is not a valid number."""
    import phonenumbers

    region = (country or get_settings().default_country or "PK").upper()
    try:
        n = phonenumbers.parse(value.strip(), region)
    except phonenumbers.NumberParseException:
        return None
    return phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164) if phonenumbers.is_valid_number(n) else None


def normalize_recipient(value: str, country: str | None = None) -> str:
    value = value.strip()
    if value.lower().startswith("discord:"):
        return "discord:" + value.split(":", 1)[1].strip()
    if "@" in value:
        return value.lower()
    phone = normalize_phone(value, country)
    if phone:
        return phone
    digits = "".join(c for c in value if c.isdigit())
    return ("+" + digits) if digits else value


# Values chosen at runtime in the model gateway (app/gateway.py). They are validated there, saved in the
# database, and win over .env until reset, so every get_settings() caller follows the gateway without a restart.
_overrides: dict[str, object] = {}


def set_overrides(values: dict[str, object]) -> None:
    global _overrides
    _overrides = dict(values)
    get_settings.cache_clear()


def env_settings() -> Settings:
    """The settings from .env and the environment only, without gateway overrides."""
    return Settings()


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    return s.model_copy(update=_overrides) if _overrides else s
