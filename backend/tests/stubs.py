"""Stands in for Supabase Auth and the judge in the tests, which reach neither."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from openrouter import OpenRouter

SUPABASE_URL = "https://project.supabase.test"
KEY_ID = "test-key"
API_KEY = "the-agents-key-in-every-test-0123456789"
DANA, MARCUS = "dana.whitfield@undercover.example", "marcus.oyelaran@undercover.example"

PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
PUBLIC_KEYS = {
    "keys": [
        json.loads(ECAlgorithm.to_jwk(PRIVATE_KEY.public_key()))
        | {"kid": KEY_ID, "alg": "ES256", "use": "sig"}
    ]
}


def token(email, key=PRIVATE_KEY, **claims):
    """Sign a token as Supabase Auth does, with any of its claims changed."""
    said = {
        "iss": f"{SUPABASE_URL}/auth/v1",
        "aud": "authenticated",
        "exp": datetime.now(UTC) + timedelta(hours=1),
        "email": email,
    }
    return jwt.encode(said | claims, key, algorithm="ES256", headers={"kid": KEY_ID})


def headers(email):
    """The header that a signed-in handler's dashboard sends."""
    return {"Authorization": f"Bearer {token(email)}"}


def sign_in(client, email):
    """Make every later request from a client as this handler."""
    client.headers.update(headers(email))
    return client


def graded(probabilities=(0, 0.1, 0.8, 0.1), grounds=0.9, section=0.2, cost=0.00002):
    """Jev's answer, with the probability of an F, a C, a B and an A."""
    score = sum(n * p for n, p in enumerate(probabilities))
    shares = {str(n): p for n, p in enumerate(probabilities)}
    answers = {
        "grade": {"type": "score", "score": score, "probabilities": shares},
        "same_grounds": {"type": "noul", "noul": grounds},
        "same_section": {"type": "noul", "noul": section},
    }
    usage = {"input_tokens": 500, "output_tokens": 3, "cost": cost}
    body = {"model": "typesafe/jev-1.13", "answers": answers, "usage": usage}
    return httpx.Response(200, json=body)


def judge(answer):
    """The judge's client, on a stub endpoint that answers each request."""
    transport = httpx.MockTransport(answer)
    return OpenRouter(api_key="test-key", client=httpx.Client(transport=transport))
