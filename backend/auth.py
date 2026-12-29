"""Who is signed in: checks a Supabase Auth token and finds the handler it is for."""

import os
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from backend.db import Db, one
from backend.models import Handler
from backend.tables import handlers

ALGORITHMS = ["ES256", "RS256"]
AUDIENCE = "authenticated"
KEYS_TIMEOUT = 10

bearer = HTTPBearer(auto_error=False)
router = APIRouter()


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
            options={"require": ["exp", "email"]},
        )
    except jwt.PyJWKClientConnectionError as error:
        away = "Supabase can't be reached to check who you are"
        raise HTTPException(503, away) from error
    except jwt.PyJWTError as error:
        raise HTTPException(
            401, "Your sign-in isn't valid any more. Sign in again"
        ) from error


def signed_in(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Db,
) -> Handler:
    """Return the handler who is signed in, or refuse the request."""
    if credentials is None:
        raise HTTPException(401, "Sign in first")
    email = read_token(credentials.credentials)["email"]
    # A transaction of its own, so the operation can still begin one.
    with db.begin():
        row = one(db, select(handlers).where(handlers.c.email == email))
    if row is None:
        raise HTTPException(403, f"{email} isn't one of our claims handlers")
    return Handler.model_validate(dict(row))


SignedIn = Annotated[Handler, Depends(signed_in)]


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


@router.get("/me", operation_id="get_signed_in_handler")
def get_signed_in_handler(handler: SignedIn) -> Handler:
    """Read the handler who is signed in, and whether they can sign off any payout."""
    return handler
