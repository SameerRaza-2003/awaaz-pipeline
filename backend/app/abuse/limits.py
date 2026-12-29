"""Rate limits per device and per trusted contact.

Limits only ever refuse a new interview, an interview message or a Setup test message. They never apply to an emergency
alert, its location updates, or sending a report that is already written. The one emergency limit, repeated automated
calls to the same contact, lives in the Outbound Guard.
"""

import hashlib
import hmac
import re
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import Integer, String, delete, func, select
from sqlalchemy.orm import Mapped, mapped_column

from app.config import get_settings
from app.db import Base, SessionLocal, SessionRow, TZDateTime, utcnow

Action = Literal["report_start", "report_submit", "message", "contact_test", "network", "login"]
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class RateHit(Base):
    __tablename__ = "rate_hits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String)
    key: Mapped[str] = mapped_column(String, index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True)


def _digest(kind: str, value: str) -> str:
    s = get_settings()
    secret = hashlib.sha256(("abuse-key:" + s.police_service_key + s.data_encryption_key).encode()).digest()
    return hmac.new(secret, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:32]


def device_key(device_id: str | None) -> str | None:
    """Only a keyed hash of the browser's random id is stored. None if the browser sent no usable id."""
    return _digest("device", device_id) if device_id and DEVICE_ID_RE.match(device_id) else None


def network_key(address: str) -> str:
    """The client address, hashed like the device id. Only used on a public deployment (see app/api/guards.py)."""
    return _digest("network", address)


def contact_key(recipient: str) -> str:
    return _digest("contact", recipient)


async def session_key(session_id: str) -> str:
    """The device behind a session. Without a device id the session stands alone, so strangers never share a limit."""
    async with SessionLocal() as db:
        row = await db.get(SessionRow, session_id)
    return (row.device_key if row else None) or f"session:{session_id}"


def rule(action: Action) -> tuple[int, int]:
    """(maximum, window in seconds). A maximum of 0 switches the limit off."""
    s = get_settings()
    return {
        "report_start": (s.limit_report_starts, s.limit_report_window_s),
        "report_submit": (s.limit_report_submissions, s.limit_report_window_s),
        "message": (s.limit_messages, s.limit_message_window_s),
        "contact_test": (s.limit_contact_tests, s.limit_contact_window_s),
        "network": (s.limit_network, s.limit_network_window_s),
        "login": (s.limit_logins, s.limit_login_window_s),
    }[action]


async def record(action: Action, key: str) -> int:
    async with SessionLocal() as db:
        row = RateHit(action=action, key=key)
        db.add(row)
        await db.commit()
        return row.id


async def reached(action: Action, key: str) -> bool:
    maximum, window = rule(action)
    if maximum <= 0:
        return False
    async with SessionLocal() as db:
        n = await db.scalar(
            select(func.count(RateHit.id)).where(
                RateHit.action == action, RateHit.key == key, RateHit.created_at > utcnow() - timedelta(seconds=window)
            )
        )
    return (n or 0) >= maximum


async def allow(action: Action, key: str) -> bool:
    """Count this attempt and say whether it is within the limit. Refused attempts do not extend the wait."""
    maximum, window = rule(action)
    if maximum <= 0:
        return True
    # Insert first, then count up to this row: two simultaneous attempts can never both take the last place.
    hit_id = await record(action, key)
    async with SessionLocal() as db:
        n = await db.scalar(
            select(func.count(RateHit.id)).where(
                RateHit.action == action,
                RateHit.key == key,
                RateHit.id <= hit_id,
                RateHit.created_at > utcnow() - timedelta(seconds=window),
            )
        )
        if (n or 0) <= maximum:
            return True
        await db.execute(delete(RateHit).where(RateHit.id == hit_id))
        await db.commit()
    return False


async def forget_old() -> None:
    """Hits are useless once every window has passed, so they are not kept."""
    s = get_settings()
    longest = max(s.limit_report_window_s, s.limit_message_window_s, s.limit_contact_window_s,
                  s.limit_network_window_s, s.limit_login_window_s)
    async with SessionLocal() as db:
        await db.execute(delete(RateHit).where(RateHit.created_at < utcnow() - timedelta(seconds=longest)))
        await db.commit()
