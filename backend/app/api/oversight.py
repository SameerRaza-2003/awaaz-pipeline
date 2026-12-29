"""The higher authority's view. Its accounts and tokens are separate from the authorities', reviewer's and survivors'."""

import base64
import hashlib
import hmac
import json
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app import audit
from app.api.guards import SIGN_IN
from app.config import get_settings
from app.oversight import queries
from app.oversight import reports as status_reports
from app.police.db import STATUSES
from app.staff import check_password

router = APIRouter(prefix="/api/oversight", tags=["oversight"])
TOKEN_TTL_S = 12 * 3600


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


class OutcomeIn(BaseModel):
    outcome: Literal["verified", "follow_up", "more_info"]
    findings: str = Field(max_length=2000)

    @field_validator("findings")
    @classmethod
    def _findings(cls, v: str) -> str:
        if len(v.strip()) < 5:
            raise ValueError("write your findings")
        return v.strip()


class ContactRequest(BaseModel):
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        if len(v.strip()) < 10:
            raise ValueError("write why you need to contact them")
        return v.strip()


def _sign(payload: str) -> str:
    s = get_settings()
    secret = hashlib.sha256(("oversight-token:" + s.police_service_key + s.data_encryption_key).encode()).digest()
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()


def issue_token(username: str) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"o": username, "exp": int(time.time()) + TOKEN_TTL_S}).encode()).decode()
    return f"{payload}.{_sign(payload)}"


def overseer(authorization: str | None = Header(default=None)) -> str:
    payload, _, sig = (authorization or "").removeprefix("Bearer ").strip().rpartition(".")
    if payload and hmac.compare_digest(sig.encode(), _sign(payload).encode()):
        data = json.loads(base64.urlsafe_b64decode(payload))
        # Removing an account from the settings ends its logins at once.
        if data["exp"] > time.time() and data["o"] in get_settings().oversight_accounts:
            return data["o"]
    raise HTTPException(401, "higher authority login required")


@router.post("/login", dependencies=[SIGN_IN])
async def login(body: LoginIn):
    if not check_password(get_settings().oversight_accounts, body.username, body.password):
        raise HTTPException(401, "invalid credentials")
    await audit.record("oversight.signed_in", body.username, actor=body.username)
    return {"token": issue_token(body.username), "username": body.username}


@router.get("/me")
async def me(user: str = Depends(overseer)):
    return {"username": user}


@router.get("/reports")
async def reports(
    user: str = Depends(overseer),
    authority: str | None = None,
    status: Literal[STATUSES] | None = None,  # type: ignore[valid-type]
    since: AwareDatetime | None = Query(default=None, alias="from"),
    until: AwareDatetime | None = Query(default=None, alias="to"),
    outcome: Literal["pending", "verified", "follow_up", "more_info"] | None = None,
):
    return await queries.list_reports(office=authority, status=status, since=since, until=until, outcome=outcome)


@router.get("/reports/{report_id}")
async def report(report_id: int, user: str = Depends(overseer)):
    d = await queries.detail(report_id)
    if d is None:
        raise HTTPException(404, "not found")
    return d


@router.post("/reports/{report_id}/outcome")
async def outcome(report_id: int, body: OutcomeIn, user: str = Depends(overseer)):
    if not await queries.decide(report_id, body.outcome, body.findings, user):
        raise HTTPException(404, "not found")
    return await queries.detail(report_id)


@router.get("/audit")
async def audit_log(user: str = Depends(overseer)):
    return {"entries": await audit.history(areas=queries.AUDIT_AREAS, limit=500)}


@router.post("/reports/{report_id}/resend")
async def resend(report_id: int, user: str = Depends(overseer)):
    done = await status_reports.resend(report_id, user)
    if done is None:
        raise HTTPException(404, "not found")
    if not done:
        raise HTTPException(409, "There is no failed copy to send again.")
    return await queries.detail(report_id)


@router.post("/reports/{report_id}/contact")
async def contact(report_id: int, body: ContactRequest, response: Response, user: str = Depends(overseer)):
    """Shown on screen only: never part of a report, the list or an email."""
    details = await queries.reveal_contact(report_id, body.reason, user)
    if details is None:
        raise HTTPException(404, "The complainant has not agreed to be contacted.")
    response.headers["Cache-Control"] = "no-store"
    return details
