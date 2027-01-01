"""Who is calling: a handler, by a Supabase Auth token, or the agent, by its key.

Every router names one of the three kinds of access below. The key never stands in
for a handler.
"""

import os
import secrets
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, RowMapping, select

from backend.db import on_own_connection, one
from backend.models import Handler
from backend.tables import handlers

ALGORITHMS = ["ES256", "RS256"]
AUDIENCE = "authenticated"
KEYS_TIMEOUT = 10
# Seconds our clock may differ from Supabase's, so a new token isn't refused.
CLOCK_LEEWAY = 30

bearer = HTTPBearer(auto_error=False)
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


@lru_cache
def signing_keys(issuer: str) -> jwt.PyJWKClient:
    """Return the project's public keys, which the client fetches and keeps."""
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=KEYS_TIMEOUT)


def read_token(token: str) -> dict[str, Any]:
    """Return what a sign-in's token says, or answer 401 when it isn't valid."""
    issuer = f"{os.environ['VITE_SUPABASE_URL']}/auth/v1"
    try:
        return jwt.decode(
            token,
            signing_keys(issuer).get_signing_key_from_jwt(token),
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            issuer=issuer,
            leeway=CLOCK_LEEWAY,
            options={"require": ["exp", "email"]},
        )
    except jwt.PyJWKClientConnectionError as error:
        away = "Supabase can't be reached to check who you are"
        raise HTTPException(503, away) from error
    except jwt.PyJWTError as error:
        raise HTTPException(
            401, "Your sign-in isn't valid any more. Sign in again"
        ) from error


def find_handler(db: Connection, email: str) -> RowMapping | None:
    """Read the handler with an email address, if there is one."""
    once = db.execution_options(isolation_level="AUTOCOMMIT")
    return one(once, select(handlers).where(handlers.c.email == email))


async def signed_in(credentials: Credentials) -> Handler:
    """Return the handler who is signed in, or refuse the request."""
    if credentials is None:
        raise HTTPException(401, "Sign in first")
    said = await run_in_threadpool(read_token, credentials.credentials)
    email = said["email"]
    row = await on_own_connection(find_handler, email)
    if row is None:
        raise HTTPException(403, f"{email} isn't one of our claims handlers")
    return Handler.model_validate(dict(row))


SignedIn = Annotated[Handler, Depends(signed_in)]


def has_key(sent: Annotated[str | None, Depends(key_header)]) -> bool:
    """Say whether a request has the agent's key; with none set, no request does."""
    key = os.getenv("UNDERCOVER_API_KEY")
    if not key or not sent:
        return False
    return secrets.compare_digest(sent.encode(), key.encode())


HasKey = Annotated[bool, Depends(has_key)]


def from_agent(right_key: HasKey) -> None:
    """Refuse a request without the agent's key."""
    if not right_key:
        raise HTTPException(401, "This needs the agent's key in X-API-Key")


async def from_agent_or_handler(right_key: HasKey, credentials: Credentials) -> None:
    """Refuse a request with neither the agent's key nor a handler's sign-in."""
    if not right_key:
        await signed_in(credentials)


AGENT_ONLY = [Depends(from_agent)]
AGENT_OR_HANDLER = [Depends(from_agent_or_handler)]
HANDLER_ONLY = [Depends(signed_in)]


def require_senior(handler: Handler) -> Handler:
    """Refuse a handler who can't sign off payouts over the limit."""
    if not handler.can_approve_over_limit:
        raise HTTPException(
            403,
            f"{handler.name} can't do this. It needs a handler who can sign off"
            " payouts over the approval limit",
        )
    return handler


def senior(handler: SignedIn) -> Handler:
    """Return the handler who is signed in, if they can sign off over the limit."""
    return require_senior(handler)


Senior = Annotated[Handler, Depends(senior)]


handler_routes = APIRouter(dependencies=HANDLER_ONLY)


@handler_routes.get("/me", operation_id="get_signed_in_handler")
def get_signed_in_handler(handler: SignedIn) -> Handler:
    """Read the handler who is signed in, and whether they can sign off any payout."""
    return handler
