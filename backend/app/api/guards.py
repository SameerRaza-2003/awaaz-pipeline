"""Per-address limits for a public deployment.

The per-device limits trust a random id the browser sends, so a script can dodge them by sending a new id each time.
On a server the internet can reach, these limits count by client address as well: the routes that spend model credit
or create records, and every sign-in. They never apply to the emergency routes (danger, location, safe).

The address comes from the tunnel's X-Forwarded-For header. uvicorn trusts that header only from 127.0.0.1
(scripts/serve_public.ps1), and the backend listens only there, so a client cannot choose its own address.
"""

from fastapi import Depends, HTTPException, Request

from app.abuse import limits
from app.config import get_settings


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def per_address(action: limits.Action, message: str):
    async def guard(request: Request) -> None:
        if not get_settings().public_deployment:
            return
        if not await limits.allow(action, limits.network_key(_address(request))):
            raise HTTPException(429, message)

    return Depends(guard)


SPENDS = per_address("network", "Too many requests from this network. Please wait a while and try again. "
                                "If you are in danger, the emergency button still works.")
SIGN_IN = per_address("login", "Too many sign-in attempts from this network. Please wait 15 minutes and try again.")
