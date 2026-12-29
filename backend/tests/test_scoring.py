import pytest

from backend.scoring import Answer, is_right, mistake_cost, run_scores


@pytest.mark.parametrize(
    ("answer", "expected", "right", "cost"),
    [
        (("approve", 420), ("approve", 420), True, 0),
        (("approve", 421.1), ("approve", 420.1), True, 1),
        (("approve", 419.09), ("approve", 420.1), False, 1.01),
        (("approve", 300), ("approve", 420), False, 120),
        (("decline", 0), ("approve", 420), False, 1500),
        (("decline", 0), ("refer", 0), False, 1500),
        (("approve", 640), ("decline", 0), False, 640),
        (("approve", 640), ("refer", 0), False, 640),
        (("refer", 0), ("approve", 420), False, 50),
        (("refer", 0), ("decline", 0), False, 50),
        (("refer", 0), ("refer", 0), True, 0),
        (("decline", 0), ("decline", 0), True, 0),
    ],
)
def test_each_kind_of_answer(answer, expected, right, cost):
    pair = Answer(*answer), Answer(*expected)
    assert is_right(*pair) == right
    assert mistake_cost(*pair) == cost


def test_a_runs_scores():
    pairs = [
        (Answer("approve", 420), Answer("approve", 420)),
        (Answer("approve", 300), Answer("approve", 420)),
        (Answer("decline", 0), Answer("approve", 200)),
        (Answer("refer", 0), Answer("refer", 0)),
    ]
    assert run_scores(pairs) == {
        "decision_accuracy": 0.75,
        "accuracy": 0.5,
        "cost_of_mistakes": 1620,
        "straight_through": 0.75,
    }
