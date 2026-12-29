"""Review queue for the designated human reviewer. Its login is separate from the authorities' and survivors' accounts."""

import base64
import hashlib
import hmac
import json
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from app import audit
from app.abuse import review
from app.api.guards import SIGN_IN
from app.config import get_settings

router = APIRouter(prefix="/api/review", tags=["review"])
TOKEN_TTL_S = 12 * 3600


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


class DecisionIn(BaseModel):
    decision: Literal["clear", "hold"]
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        if len(v.strip()) < 5:
            raise ValueError("write a short reason")
        return v.strip()


def _sign(payload: str) -> str:
    s = get_settings()
    secret = hashlib.sha256(("reviewer-token:" + s.police_service_key + s.data_encryption_key).encode()).digest()
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()


def issue_token(username: str) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"r": username, "exp": int(time.time()) + TOKEN_TTL_S}).encode()).decode()
    return f"{payload}.{_sign(payload)}"


def reviewer(authorization: str | None = Header(default=None)) -> str:
    payload, _, sig = (authorization or "").removeprefix("Bearer ").strip().rpartition(".")
    if payload and hmac.compare_digest(sig.encode(), _sign(payload).encode()):
        data = json.loads(base64.urlsafe_b64decode(payload))
        # The account must still be the configured one, so renaming or removing the reviewer ends old logins.
        if data["exp"] > time.time() and data["r"] == get_settings().reviewer_user:
            return data["r"]
    raise HTTPException(401, "reviewer login required")


@router.post("/login", dependencies=[SIGN_IN])
async def login(body: LoginIn):
    s = get_settings()
    ok_user = hmac.compare_digest(body.username.encode(), s.reviewer_user.encode())
    ok_password = hmac.compare_digest(body.password.encode(), s.reviewer_password.encode())
    if not (s.reviewer_user and s.reviewer_password and ok_user and ok_password):
        raise HTTPException(401, "invalid credentials")
    return {"token": issue_token(body.username), "username": body.username}


@router.get("/cases")
async def cases(user: str = Depends(reviewer)):
    return {"cases": await review.queue()}


@router.get("/cases/{public_ref}")
async def case(public_ref: str, user: str = Depends(reviewer)):
    d = await review.detail(public_ref)
    if d is None:
        raise HTTPException(404, "not found")
    return d


@router.post("/cases/{public_ref}/decision")
async def decision(public_ref: str, body: DecisionIn, user: str = Depends(reviewer)):
    if await review.detail(public_ref) is None:
        raise HTTPException(404, "not found")
    if not await review.decide(public_ref, body.decision, body.reason, user):
        raise HTTPException(409, "This case was already cleared.")
    return await review.detail(public_ref)


@router.get("/audit")
async def audit_log(user: str = Depends(reviewer)):
    return {"entries": await audit.history(areas=("abuse",), limit=200)}
