"""The measures of an evaluation: the agent's answers against the handlers'."""

from collections.abc import Sequence
from dataclasses import dataclass

from backend.models import DecisionKind

WRONGFUL_DECLINE = 1500.0
NEEDLESS_REFERRAL = 50.0
CLOSE_ENOUGH = 1.0


@dataclass(frozen=True)
class Answer:
    """A decision and its payout, from the agent or a handler."""

    decision: DecisionKind
    payout: float


UNDECIDED = Answer("refer", 0.0)


def difference(answer: Answer, expected: Answer) -> float:
    """Return how far apart two payouts are, to the cent."""
    return round(abs(answer.payout - expected.payout), 2)


def is_right(answer: Answer, expected: Answer) -> bool:
    """Say whether the decision matches and the payout is within a dollar."""
    same = answer.decision == expected.decision
    return same and difference(answer, expected) <= CLOSE_ENOUGH


def mistake_cost(answer: Answer, expected: Answer) -> float:
    """Return what the agent's answer costs UnderCover, against the handler's."""
    if answer.decision == expected.decision:
        return difference(answer, expected)
    if answer.decision == "decline":
        return WRONGFUL_DECLINE
    return answer.payout if answer.decision == "approve" else NEEDLESS_REFERRAL


def average(values: Sequence[float | None]) -> float | None:
    """Average the values there are, or return None when there are none."""
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def run_scores(pairs: Sequence[tuple[Answer, Answer]]) -> dict[str, float]:
    """Score a run's answers, each paired with the handler's."""
    same = [answer.decision == expected.decision for answer, expected in pairs]
    straight = [answer.decision != "refer" for answer, _ in pairs]
    return {
        "decision_accuracy": sum(same) / len(pairs),
        "accuracy": sum(is_right(*pair) for pair in pairs) / len(pairs),
        "cost_of_mistakes": round(sum(mistake_cost(*pair) for pair in pairs), 2),
        "straight_through": sum(straight) / len(pairs),
    }
