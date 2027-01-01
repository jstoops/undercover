"""What the tests share: decisions, and stand-ins for Supabase Auth and the judge."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from openrouter import OpenRouter
from sqlalchemy import insert, select

from backend.auth import find_handler
from backend.configuration import current_version
from backend.db import engine
from backend.evaluations import add_evaluation
from backend.models import ClaimSet, EvaluationRequest, Handler
from backend.rounds import open_round
from backend.runs import create_dispatch, load_run
from backend.tables import calculations, claims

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
    """The judge's client, on a stub endpoint that answers each request.

    It is given an async client too. It would close one of its own with asyncio.run
    whenever it is garbage collected, which clears the event loop of the test going on.
    """
    transport = httpx.MockTransport(answer)
    return OpenRouter(
        api_key="test-key",
        client=httpx.Client(transport=transport),
        async_client=httpx.AsyncClient(transport=transport),
    )


def calculated(claim_id, payout):
    """Keep a calculation of a payout for a claim's try, as calculate_payout does."""
    lines = [{"step": "What the claim comes to", "amount": payout}]
    thread = select(claims.c.thread_id).where(claims.c.claim_id == claim_id)
    with engine().begin() as db:
        if thread_id := db.execute(thread).scalar():
            made = {"thread_id": thread_id, "lines": lines, "payout": payout}
            db.execute(insert(calculations).values(made))


def decide(client, claim_id, decision, payout=0.0, **changed):
    """Record a decision as the agent does, with an approval's payout worked out."""
    if decision == "approve":
        calculated(claim_id, payout)
    record = {
        "decision": decision,
        "payout": payout,
        "reason": "The wording settles it.",
        "section": "Section 5, Baggage and Personal Effects",
        "decided_by": "UnderCover Agent, version 1",
    }
    return client.post(f"/api/claims/{claim_id}/decision", json=record | changed)


# Work of the agent's, recorded as a handler's request records it. These take no turn
# and ask no agent, so a test can have several pieces of work at once.


def started(record, *given):
    """Record a run, and return it with its claims."""
    with engine().begin() as db:
        return load_run(db, record(db, *given)).model_dump(mode="json")


def start_dispatch(agents=3):
    return started(create_dispatch, agents)


def start_evaluation(claim_set: ClaimSet = "evaluation", tiny=True, agents=5):
    asked = EvaluationRequest(agents=agents, claim_set=claim_set, tiny=tiny)
    with engine().begin() as db:
        version = current_version(db)
    return started(add_evaluation, asked, version, None)


def start_round(email=DANA):
    """Open a round for a handler, and return its id."""
    with engine().connect() as db:
        handler = Handler.model_validate(dict(find_handler(db, email) or {}))
    with engine().begin() as db:
        return open_round(db, handler)
