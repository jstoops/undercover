import pytest

from agent import __main__ as cli
from agent import api, harness

MODEL, CLAIMS = object(), object()


@pytest.fixture
def ran(backend, monkeypatch):
    calls = []
    monkeypatch.setattr(
        harness,
        "work_claim",
        lambda claim_id, *given: (
            calls.append(("claim", claim_id, *given)) or f"{claim_id}: decline"
        ),
    )
    monkeypatch.setattr(
        harness,
        "run_queue",
        lambda cap, *given: calls.append(("queue", cap, *given)) or "The summary.",
    )
    return calls


def run(*argv):
    cli.run(list(argv), MODEL, CLAIMS)  # pyright: ignore


def test_works_every_waiting_claim(ran, capsys):
    run()
    assert ran == [("queue", 25, MODEL, CLAIMS)]
    assert capsys.readouterr().out == "The summary.\n"


def test_works_up_to_a_cap(ran):
    run("--cap", "5")
    assert ran == [("queue", 5, MODEL, CLAIMS)]


def test_works_one_claim(ran, capsys):
    run("CLM-1005")
    assert ran == [("claim", "CLM-1005", CLAIMS)]
    assert capsys.readouterr().out == "CLM-1005: decline\n"


def test_says_when_nothing_is_waiting(ran, monkeypatch, capsys):
    monkeypatch.setattr(api, "waiting_claims", list)
    run()
    assert ran == []
    assert capsys.readouterr().out == "No claims are waiting.\n"


def test_a_stopped_claim_is_work_even_when_none_are_waiting(backend, ran, monkeypatch):
    backend.post("/api/claims/CLM-1001/start", json={"thread_id": "t1"})
    monkeypatch.setattr(api, "waiting_claims", list)
    run()
    assert ran == [("queue", 1, MODEL, CLAIMS)]
