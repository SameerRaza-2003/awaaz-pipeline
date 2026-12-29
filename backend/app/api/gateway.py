"""Model gateway API for staff: see and change which model serves each AI task (app/gateway.py).

Uses the reviewer login: the same trusted staff account that clears cases. Every change is audited.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import gateway
from app.api.review import reviewer

router = APIRouter(prefix="/api/gateway", tags=["gateway"])


class ChangesIn(BaseModel):
    changes: dict[str, Any] = Field(max_length=len(gateway.CONTROLS))  # null value = reset to the .env default


class PresetIn(BaseModel):
    name: str = Field(max_length=40)


@router.get("")
async def get_gateway(user: str = Depends(reviewer)):
    return await gateway.status()


@router.put("")
async def put_gateway(body: ChangesIn, user: str = Depends(reviewer)):
    try:
        await gateway.update(body.changes, user)
    except gateway.GatewayError as e:
        raise HTTPException(422, {"errors": e.errors}) from None
    return await gateway.status()


@router.post("/preset")
async def preset(body: PresetIn, user: str = Depends(reviewer)):
    try:
        await gateway.apply_preset(body.name, user)
    except gateway.GatewayError as e:
        raise HTTPException(422, {"errors": e.errors}) from None
    return await gateway.status()
