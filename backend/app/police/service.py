import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update

from app.config import get_settings
from app.crypto import decrypt, decrypt_json, encrypt, encrypt_json
from app.db import utcnow
from app.events import POLICE_STREAM, bus
from app.police.db import STATUSES, Complaint, PoliceSession, StatusHistory
from app.police.redact import redact_note
from app.staff import check_password

TOKEN_TTL_S = 12 * 3600


class OversightContact(BaseModel):
    """Written by her for this purpose, so she knows exactly what a higher authority can see."""

    name: str = Field(default="", max_length=80)
    contact: str = Field(max_length=200)
    instructions: str = Field(default="", max_length=300)  # a safe time or way to reach her

    @field_validator("name", "contact", "instructions")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("contact")
    @classmethod
    def _contact(cls, v: str) -> str:
        if len(v) < 5:
            raise ValueError("write a phone number, email or another way to reach you")
        return v


class ComplaintIn(BaseModel):
    public_ref: str = Field(min_length=4, max_length=40)
    full_text: str = Field(min_length=20)
    complainant_name: str | None = None
    complainant_contact: str | None = None
    complainant_address: str | None = None
    accused: str | None = None
    country: str = Field(min_length=2, max_length=10)
    city: str | None = None
    harassment_type: str | None = None
    oversight_contact: OversightContact | None = None


def _secret() -> bytes:
    s = get_settings()
    return hashlib.sha256(("police-token:" + s.police_service_key + s.data_encryption_key).encode()).digest()


def issue_token(username: str) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"u": username, "exp": int(time.time()) + TOKEN_TTL_S}).encode())
    sig = hmac.new(_secret(), payload, hashlib.sha256).hexdigest()
    return f"{payload.decode()}.{sig}"


def verify_token(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    expected = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
    except ValueError:
        return None
    if data.get("exp", 0) < time.time():
        return None
    return data.get("u")


def check_login(username: str, password: str) -> bool:
    return check_password(get_settings().police_accounts, username, password)


def office_of(username: str) -> str:
    account = get_settings().police_accounts.get(username)
    return account.office if account else username


def check_service_key(key: str | None) -> bool:
    return bool(key) and hmac.compare_digest(key, get_settings().police_service_key)  # type: ignore[arg-type]


def _new_police_ref() -> str:
    return f"BH-{secrets.randbelow(900000) + 100000}"


async def intake(c: ComplaintIn) -> Complaint:
    async with PoliceSession() as db:
        existing = await db.scalar(select(Complaint).where(Complaint.public_ref == c.public_ref))
        if existing:  # idempotent on public_ref
            return existing
        while True:
            ref = _new_police_ref()
            if await db.get(Complaint, ref) is None:
                break
        now = utcnow()
        row = Complaint(
            police_ref=ref,
            public_ref=c.public_ref,
            received_at=now,
            status="NEW",
            full_text_enc=encrypt(c.full_text),
            complainant_name_enc=encrypt(c.complainant_name),
            complainant_contact_enc=encrypt(c.complainant_contact),
            complainant_address_enc=encrypt(c.complainant_address),
            accused_enc=encrypt(c.accused),
            country=c.country.upper(),
            city=c.city,
            harassment_type=c.harassment_type,
            oversight_contact_enc=encrypt_json(c.oversight_contact.model_dump()) if c.oversight_contact else None,
            last_updated=now,
        )
        db.add(row)
        db.add(StatusHistory(police_ref=ref, status="NEW", changed_at=now, note="Complaint received"))
        await db.commit()
    await bus.publish(
        POLICE_STREAM,
        "status",
        agent="police_system",
        node="police_dispatch_agent",
        data={
            "message": f"New complaint {ref} received",
            "police_ref": ref,
            "city": c.city,
            "harassment_type": c.harassment_type,
        },
    )
    return row


def summary(c: Complaint) -> dict[str, Any]:
    return {
        "police_ref": c.police_ref,
        "public_ref": c.public_ref,
        "received_at": c.received_at.isoformat(),
        "status": c.status,
        "country": c.country,
        "city": c.city,
        "harassment_type": c.harassment_type,
        "last_updated": c.last_updated.isoformat(),
    }


async def list_complaints() -> list[Complaint]:
    async with PoliceSession() as db:
        return list((await db.scalars(select(Complaint).order_by(Complaint.received_at.desc()))).all())


async def get_complaint(police_ref: str) -> Complaint | None:
    async with PoliceSession() as db:
        return await db.get(Complaint, police_ref)


async def detail(police_ref: str) -> dict[str, Any] | None:
    async with PoliceSession() as db:
        c = await db.get(Complaint, police_ref)
        if c is None:
            return None
        hist = (
            await db.scalars(
                select(StatusHistory).where(StatusHistory.police_ref == police_ref).order_by(StatusHistory.id)
            )
        ).all()
    return {
        **summary(c),
        "full_text": decrypt(c.full_text_enc),
        "complainant_name": decrypt(c.complainant_name_enc),
        "complainant_contact": decrypt(c.complainant_contact_enc),
        "complainant_address": decrypt(c.complainant_address_enc),
        "accused": decrypt(c.accused_enc),
        "history": [
            {"status": h.status, "changed_at": h.changed_at.isoformat(), "note": h.note or (f"Updated by {h.changed_by}" if h.changed_by else None)}
            for h in hist
        ],
    }


async def update_status(police_ref: str, status: str, note: str | None, actor: str) -> Complaint | None:
    from app.oversight import reports

    status = status.upper()
    if status not in STATUSES:
        raise ValueError(f"unknown status {status}")
    async with PoliceSession() as db:
        while True:
            c = await db.get(Complaint, police_ref, populate_existing=True)
            if c is None:
                return None
            previous, now = c.status, utcnow()
            # Only from the status we read, so two officers saving at once are both recorded with the right previous status.
            res = await db.execute(
                update(Complaint).where(Complaint.police_ref == police_ref, Complaint.status == previous).values(status=status, last_updated=now)
            )
            if res.rowcount == 1:
                break
            await db.rollback()
        db.add(StatusHistory(police_ref=police_ref, status=status, changed_at=now, note=(note or "").strip() or None,
                             previous_status=previous, office=office_of(actor), changed_by=actor))
        await db.commit()
        await db.refresh(c)
    await bus.publish(
        POLICE_STREAM,
        "status",
        agent="police_system",
        node="police_status_agent",
        data={"message": f"{police_ref} marked {status}", "police_ref": police_ref, "status": status},
    )
    await reports.process_changes()
    return c


# ---------------- what the higher authorities may know: never the complainant, the account or the police reference ----------------


@dataclass
class StatusChange:
    change_id: int
    public_ref: str
    received_at: datetime
    previous_status: str
    new_status: str
    changed_at: datetime
    office: str
    changed_by: str
    note: str | None


async def unreported_changes() -> list[StatusChange]:
    """Changes saved but not yet turned into a status report, oldest first."""
    async with PoliceSession() as db:
        rows = (
            await db.execute(
                select(StatusHistory, Complaint)
                .join(Complaint, Complaint.police_ref == StatusHistory.police_ref)
                .where(
                    StatusHistory.reported_at.is_(None),
                    StatusHistory.previous_status.is_not(None),
                    StatusHistory.previous_status != StatusHistory.status,  # a note alone is not a status change
                )
                .order_by(StatusHistory.id)
            )
        ).all()
    return [
        StatusChange(h.id, c.public_ref, c.received_at, h.previous_status, h.status, h.changed_at, h.office, h.changed_by, redact_note(h.note, c))
        for h, c in rows
    ]


async def mark_reported(change_id: int) -> None:
    async with PoliceSession() as db:
        await db.execute(update(StatusHistory).where(StatusHistory.id == change_id).values(reported_at=utcnow()))
        await db.commit()


async def case_without_identity(public_ref: str) -> dict[str, Any] | None:
    async with PoliceSession() as db:
        c = await db.scalar(select(Complaint).where(Complaint.public_ref == public_ref))
        if c is None:
            return None
        hist = (await db.scalars(select(StatusHistory).where(StatusHistory.police_ref == c.police_ref).order_by(StatusHistory.id))).all()
    return {
        "public_ref": c.public_ref,
        "received_at": c.received_at.isoformat(),
        "status": c.status,
        "country": c.country,
        "harassment_type": c.harassment_type,
        "contact_allowed": c.oversight_contact_enc is not None,
        "history": [
            {"status": h.status, "previous_status": h.previous_status, "changed_at": h.changed_at.isoformat(), "office": h.office, "note": redact_note(h.note, c)}
            for h in hist
        ],
    }


async def oversight_contact(public_ref: str) -> dict[str, str] | None:
    """What she agreed to share with a higher authority. The caller must record who looked and why before showing it."""
    async with PoliceSession() as db:
        token = await db.scalar(select(Complaint.oversight_contact_enc).where(Complaint.public_ref == public_ref))
    return decrypt_json(token) if token else None


async def withdraw_oversight_contact(public_ref: str) -> bool:
    async with PoliceSession() as db:
        res = await db.execute(
            update(Complaint).where(Complaint.public_ref == public_ref, Complaint.oversight_contact_enc.is_not(None)).values(oversight_contact_enc=None)
        )
        await db.commit()
    return res.rowcount == 1
