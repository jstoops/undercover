"""Our rule for keeping a version, with measures worked out by hand."""

import pytest

from backend.db import read_json
from backend.models import Scores, Settings
from backend.scoring import average_scores, keep

SETTINGS = Settings(approval_limit=1000, **read_json("improvement.json"))
NOISE = "No measure improved by more than the noise"


def scores(accuracy=0.7, grade: float | None = 1.5, cost=0.001, seconds=10.0):
    return Scores(
        decision_accuracy=accuracy,
        accuracy=accuracy,
        cost_of_mistakes=0,
        straight_through=1,
        grade=grade,
        cost_per_claim=cost,
        seconds_per_claim=seconds,
    )


@pytest.mark.parametrize(
    ("new", "kept", "why"),
    [
        ({"accuracy": 0.84}, True, "improved by more than the noise on accuracy"),
        ({"grade": 1.7}, True, "improved by more than the noise on the grade"),
        # 0.0008 is 20% below 0.001: a fraction, not a difference.
        ({"cost": 0.0008}, True, "improved by more than the noise on cost per claim"),
        ({"seconds": 8.0}, True, "improved by more than the noise on time per claim"),
        # Exactly the noise is no improvement, though 0.8 > 0.7 + 0.1 in Python.
        ({"accuracy": 0.8}, False, NOISE),
        ({"grade": 1.65}, False, NOISE),
        ({"cost": 0.00085}, False, NOISE),
        ({"seconds": 8.5}, False, NOISE),
        ({}, False, NOISE),
        ({"accuracy": 0.59, "grade": 3}, False, "missed our objective for accuracy"),
        ({"accuracy": 1, "grade": 0.9}, False, "missed our objective for the grade"),
        ({"accuracy": 1, "grade": None}, False, "could be graded"),
        # Worse by more than the tolerance outweighs any improvement.
        ({"grade": 1.34, "accuracy": 1}, False, "tolerance on the grade"),
        ({"seconds": 12.6, "accuracy": 1}, False, "tolerance on time per claim"),
        ({"cost": 0.0021, "accuracy": 1}, False, "tolerance on cost per claim"),
        # Exactly the tolerance is allowed.
        ({"cost": 0.002, "seconds": 12.5, "accuracy": 1}, True, "accuracy"),
        ({"accuracy": 0.6, "grade": 2}, True, "the grade"),
    ],
)
def test_the_rule(new, kept, why):
    judged, reason = keep(scores(**new), scores(), SETTINGS)
    assert (judged, why in reason) == (kept, True), reason


def test_accuracy_that_got_worse_by_more_than_its_tolerance():
    kept, why = keep(scores(accuracy=0.65, grade=3), scores(accuracy=0.8), SETTINGS)
    assert (kept, "tolerance on accuracy" in why) == (False, True)


def test_a_current_version_with_no_grade_is_compared_on_the_rest():
    old = scores(grade=None)
    assert keep(scores(accuracy=0.9), old, SETTINGS)[0] is True
    assert keep(scores(), old, SETTINGS) == (False, NOISE)


def test_a_free_model_has_no_cost_to_compare():
    free = scores(cost=0)
    assert keep(scores(accuracy=0.9, cost=0), free, SETTINGS)[0] is True


def test_averages_leave_out_a_run_with_no_grade():
    averaged = average_scores([scores(0.6, 1.0), scores(0.8, None)])
    assert averaged is not None
    assert (averaged.accuracy, averaged.grade) == (pytest.approx(0.7), 1.0)
    assert average_scores([]) is None
