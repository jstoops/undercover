"""The measures of an evaluation, and our rule for keeping a new version by them."""

from collections.abc import Sequence
from dataclasses import dataclass

from backend.models import DecisionKind, Scores, Settings

WRONGFUL_DECLINE = 1500.0
NEEDLESS_REFERRAL = 50.0
CLOSE_ENOUGH = 1.0
# Drops the last digits of a difference, so that one of exactly the noise is no more
# than the noise: 0.8 is over 0.7 + 0.1 in floating point.
DIGITS = 9
RULE = (
    "A new version is kept when it meets the floors on accuracy and the grade, at"
    " least one measure improves by more than its noise and none gets worse by more"
    " than its tolerance. The averages on the held-out set decide. Accuracy and the"
    " grade compare as differences, cost and time as fractions of the old value."
)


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


def average_scores(runs: Sequence[Scores]) -> Scores | None:
    """Average some evaluations' measures; the grade, over those that have one."""
    if not runs:
        return None
    names = Scores.model_fields
    return Scores.model_validate(
        {name: average([getattr(run, name) for run in runs]) for name in names}
    )


def saving(new: float, old: float) -> float:
    """Return what a cost or a time fell by, as a fraction of the old one."""
    if not old:
        return 0.0 if not new else float("-inf")
    return round((old - new) / old, DIGITS)


def gains(new: Scores, old: Scores) -> dict[str, tuple[str, float]]:
    """Return how far each measure got better, below 0 for worse, with its name."""
    compared = {
        "accuracy": ("accuracy", round(new.accuracy - old.accuracy, DIGITS)),
        "cost": ("cost per claim", saving(new.cost_per_claim, old.cost_per_claim)),
        "seconds": (
            "time per claim",
            saving(new.seconds_per_claim, old.seconds_per_claim),
        ),
    }
    if new.grade is not None and old.grade is not None:
        compared["grade"] = ("the grade", round(new.grade - old.grade, DIGITS))
    return compared


def keep(new: Scores, old: Scores, settings: Settings) -> tuple[bool, str]:
    """Say whether our rule keeps a new version, and why, from held-out averages."""
    if new.grade is None:
        return False, "None of its explanations could be graded"
    floors = {
        "accuracy": (new.accuracy, settings.accuracy_floor),
        "the grade": (new.grade, settings.grade_floor),
    }
    missed = [name for name, (value, floor) in floors.items() if value < floor]
    if missed:
        return False, f"It missed our objective for {listed(missed)}"
    limits = settings.model_dump()
    compared = gains(new, old).items()
    worse = [name for key, (name, g) in compared if -g > limits[f"{key}_tolerance"]]
    if worse:
        return False, f"It got worse by more than the tolerance on {listed(worse)}"
    better = [name for key, (name, g) in compared if g > limits[f"{key}_noise"]]
    if better:
        return True, f"It improved by more than the noise on {listed(better)}"
    return False, "No measure improved by more than the noise"


def listed(names: Sequence[str]) -> str:
    """Join some names as a sentence does, such as accuracy, cost and time."""
    *rest, last = names
    return f"{', '.join(rest)} and {last}" if rest else last
