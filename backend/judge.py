"""The judge: Jev grades how the agent explained a decision, against the handler.

OpenRouter's Decisions endpoint is in alpha, so the call to it is written once, here.
"""

import logging
import os
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, NamedTuple, get_args

import httpx
from openrouter import OpenRouter
from openrouter.components import DecisionsNoulAnswer, DecisionsScoreAnswer
from openrouter.errors import NoResponseError, OpenRouterError

from backend.models import Grade, Letter

JEV = "typesafe/jev-1.13"
DEFAULT_ORIGIN = "https://openrouter.ai"
CALL_TIMEOUT_MS = 10_000
# A call's timeout covers each part of it, not the whole, so grading has its own.
DEADLINE = 15
AT_ONCE = 25

# Jev numbers the grades by their position, so F is 0 and A is 3.
RUBRIC: dict[Letter, str] = {
    "F": "different grounds from the handler's reason, or it contradicts the"
    " handler's reason",
    "C": "partly the same as the handler's reason: one of the handler's grounds or"
    " the section is missing, or it adds a ground the handler did not give",
    "B": "the same grounds and the same section of the policy wording as the"
    " handler's reason",
    "A": "the same grounds and section as the handler's reason, and clearly better"
    " expressed: clearer for the customer, with the section and the figures,"
    " shorter, and no jargon",
}
LETTERS: tuple[Letter, ...] = get_args(Letter)

QUESTIONS: dict[str, Any] = {
    "grade": {
        "type": "score",
        "instructions": "An expert claims handler decided a travel insurance claim"
        " and gave `handler.reason`, resting on `handler.reference`. Grade how well"
        " `agent.reason`, resting on `agent.section`, explains the same decision.",
        "criteria": [f"{letter}: {RUBRIC[letter]}" for letter in LETTERS],
    },
    "same_grounds": {
        "type": "noul",
        "instructions": "`agent.reason` gives the same main grounds for the decision"
        " as `handler.reason`",
    },
    "same_section": {
        "type": "noul",
        "instructions": "`agent.section` or `agent.reason` refers to the same section"
        " of the policy wording as `handler.reference`",
    },
}

NOTHING_TO_GRADE = Grade(score=0, letter="F", same_grounds=0, same_section=0, cost=0)

client = OpenRouter(api_key=lambda: os.environ["OPENROUTER_API_KEY"])
logger = logging.getLogger(__name__)


class HandlersAnswer(NamedTuple):
    """What the handler decided, and why."""

    decision: str
    reason: str
    reference: str


class AgentsAnswer(NamedTuple):
    """What the agent decided, and why."""

    decision: str
    reason: str
    section: str


def ask(agent: AgentsAnswer, handler: HandlersAnswer) -> Grade | None:
    """Ask Jev to grade one explanation, once; return nothing when it can't."""
    try:
        response = client.alpha.decisions.create(
            model=JEV,
            state={"handler": handler._asdict(), "agent": agent._asdict()},
            questions=QUESTIONS,
            retries=None,
            # The client ignores an address set on it, so each call carries it.
            server_url=os.getenv("OPENROUTER_ORIGIN", DEFAULT_ORIGIN),
            timeout_ms=CALL_TIMEOUT_MS,
        )
    except (OpenRouterError, NoResponseError, httpx.HTTPError) as error:
        logger.warning("The judge couldn't grade a claim: %r", error)
        return None
    grade = response.answers["grade"]
    grounds, section = (
        response.answers[name] for name in ("same_grounds", "same_section")
    )
    if (
        not isinstance(grade, DecisionsScoreAnswer)
        or not grade.probabilities
        or not isinstance(grounds, DecisionsNoulAnswer)
        or not isinstance(section, DecisionsNoulAnswer)
    ):
        logger.warning("The judge's answer had no grade in it: %r", response)
        return None
    likely = max(grade.probabilities, key=grade.probabilities.__getitem__)
    return Grade(
        score=grade.score,
        letter=LETTERS[int(likely)],
        same_grounds=grounds.noul,
        same_section=section.noul,
        cost=response.usage.cost or 0,
    )


def grade_claims(
    answers: Mapping[str, tuple[AgentsAnswer | None, HandlersAnswer]],
) -> dict[str, Grade]:
    """Grade each claim's explanation, all at once, leaving out any it can't.

    A claim the agent didn't decide gets an F without asking the judge.
    """
    grades = {
        claim_id: NOTHING_TO_GRADE
        for claim_id, (agent, _) in answers.items()
        if agent is None
    }
    pool = ThreadPoolExecutor(AT_ONCE)
    asked = {
        pool.submit(ask, agent, handler): claim_id
        for claim_id, (agent, handler) in answers.items()
        if agent is not None
    }
    done, late = wait(asked, timeout=DEADLINE)
    if late:
        logger.warning("The judge didn't grade %d claims in time", len(late))
    pool.shutdown(wait=False, cancel_futures=True)
    graded = {asked[future]: future.result() for future in done}
    return grades | {claim: grade for claim, grade in graded.items() if grade}
