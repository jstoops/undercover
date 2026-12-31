import pytest

from backend.db import engine
from backend.models import Line, PayoutInput, Policy, Trip
from backend.payout import PayoutRules, work_out_payout


@pytest.fixture
def rules(client):
    """The plans that seeding loaded."""
    with engine().connect() as db:
        return PayoutRules.load(db)


def policy(plan="premium", travelers=1, add_ons=(), trip_cost=3000):
    return Policy(
        policy_id="POL-1",
        customer_id="CUS-1",
        plan=plan,
        add_ons=list(add_ons),
        purchased_on="2026-01-01",
        sold_through="Meridian Air checkout",
        trip=Trip.model_validate(
            {
                "destination": "Rome, Italy",
                "departs_on": "2026-06-10",
                "returns_on": "2026-06-18",
                "trip_cost": trip_cost,
            }
        ),
        travelers=["Traveler"] * travelers,
        status="active",
    )


def line(kind, amount, quantity=1, nights=0, hours=0):
    return Line(
        description="A line",
        amount=amount,
        quantity=quantity,
        kind=kind,
        nights=nights,
        hours=hours,
    )


def payout(rules, held, benefit, *lines, paid_by_others=0):
    claimed = PayoutInput(
        benefit=benefit, lines=list(lines), paid_by_others=paid_by_others
    )
    return work_out_payout(held, claimed, rules, 1000).payout


@pytest.mark.parametrize(
    ("held", "benefit", "lines", "expected"),
    [
        (policy("first"), "baggage", [line("item", 900)], 500),
        (policy("first"), "baggage", [line("item", 900, quantity=2)], 900),
        (policy("first"), "baggage", [line("electronics", 900)], 500),
        (
            policy("first", add_ons=["electronics_plus"]),
            "baggage",
            [line("electronics", 1500)],
            1200,
        ),
        (policy("first"), "baggage", [line("cash", 80), line("cash", 70)], 100),
        (policy("first"), "trip_delay", [line("hotel", 900, nights=2)], 700),
        (
            policy("first", travelers=3),
            "trip_delay",
            [line("hotel", 900, nights=1)],
            700,
        ),
        (
            policy("first", travelers=2),
            "trip_delay",
            [line("meals_without_receipts", 500, hours=25)],
            140,
        ),
        (policy("premium"), "baggage", [line("item", 200)], 150),
        (policy("premium"), "trip_delay", [line("expense", 200)], 200),
        (policy("premium"), "emergency_medical", [line("expense", 3800)], 3750),
        (policy("economy"), "trip_delay", [line("expense", 900)], 300),
        (
            policy("premium", trip_cost=1200),
            "trip_cancellation",
            [line("expense", 2000)],
            1200,
        ),
    ],
)
def test_the_rules(rules, held, benefit, lines, expected):
    assert payout(rules, held, benefit, *lines) == expected


def test_what_others_paid_comes_off_before_the_deductible_and_the_maximum(rules):
    lines = [line("item", 1800, quantity=6)]
    assert payout(rules, policy(), "baggage", *lines, paid_by_others=350) == 1400


def test_a_payout_is_never_below_zero(rules):
    small = line("item", 100)
    assert payout(rules, policy(), "baggage", small, paid_by_others=250) == 0


def post(client, claim_id, amount, **missing):
    bill = line("expense", amount).model_dump()
    for name in missing:
        del bill[name]
    return client.post(
        f"/api/claims/{claim_id}/payout",
        json={"benefit": "trip_interruption", "lines": [bill], "paid_by_others": 0},
    )


def test_calculate_payout(client):
    at_limit = post(client, "CLM-1001", 1000).json()
    assert at_limit == {
        "calculation": [{"step": "A line", "amount": 1000}],
        "payout": 1000,
        "needs_sign_off": False,
    }
    assert post(client, "CLM-1001", 1000.01).json()["needs_sign_off"] is True
    assert post(client, "CLM-9999", 10).status_code == 404
    assert post(client, "CLM-1001", 10, quantity=True).status_code == 422
