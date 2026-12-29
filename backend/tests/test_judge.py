import json
import threading
import time

import httpx
import pytest

from backend import judge
from backend.tests import stubs
from backend.tests.test_evaluations import (
    QUEUE,
    WHY,
    decide,
    details,
    key,
    spend,
    start,
)

AGENT = judge.AgentsAnswer("decline", "The delay was too short.", "Section 3")
HANDLER = judge.HandlersAnswer("approve", "Over the wait.", "Section 3, Trip Delay")


@pytest.fixture
def asks(client, monkeypatch):
    """Let a test choose the judge's answers, and note what it is asked."""

    def answer_with(answer):
        asked = []

        def handle(request):
            asked.append(request)
            return answer(json.loads(request.content)["state"])

        monkeypatch.setattr(judge, "client", stubs.judge(handle))
        return asked

    return answer_with


def finish(client, run_id=1):
    return client.post(f"/api/evaluations/{run_id}/finish")


def test_asks_the_labs_three_questions_about_the_two_explanations(asks, monkeypatch):
    asked = asks(lambda _: stubs.graded())
    grade = judge.ask(AGENT, HANDLER)
    assert grade is not None
    assert (grade.letter, grade.same_grounds, grade.same_section) == ("B", 0.9, 0.2)
    [request] = asked
    assert str(request.url) == "https://openrouter.ai/api/alpha/decisions"
    assert request.extensions["timeout"] == dict.fromkeys(
        ("connect", "read", "write", "pool"), 10
    )
    sent = json.loads(request.content)
    assert sent["model"] == "typesafe/jev-1.13"
    assert sent["state"] == {
        "handler": {
            "decision": "approve",
            "reason": "Over the wait.",
            "reference": "Section 3, Trip Delay",
        },
        "agent": {
            "decision": "decline",
            "reason": "The delay was too short.",
            "section": "Section 3",
        },
    }
    assert list(sent["questions"]) == ["grade", "same_grounds", "same_section"]
    criteria = sent["questions"]["grade"]["criteria"]
    assert [level[:2] for level in criteria] == ["F:", "C:", "B:", "A:"]
    monkeypatch.setenv("OPENROUTER_ORIGIN", "http://127.0.0.1:9")
    judge.ask(AGENT, HANDLER)
    assert str(asked[1].url) == "http://127.0.0.1:9/api/alpha/decisions"


def test_the_letter_is_the_most_likely_level_and_never_the_score_rounded(asks):
    asks(lambda _: stubs.graded((0.4, 0.1, 0.2, 0.3)))
    grade = judge.ask(AGENT, HANDLER)
    assert grade is not None
    assert (grade.letter, grade.score) == ("F", pytest.approx(1.4))


KEY_LIMIT = {
    "error": {
        "code": 403,
        "message": "Key limit exceeded",
        "metadata": {"limit_source": "openrouter_key_limit"},
    }
}


@pytest.mark.parametrize("status", [402, 403, 500, 503])
def test_a_refusal_or_an_error_is_tried_once_and_leaves_no_grade(asks, status):
    asked = asks(lambda _: httpx.Response(status, json=KEY_LIMIT))
    assert judge.ask(AGENT, HANDLER) is None
    assert len(asked) == 1


def test_an_answer_with_no_probabilities_is_no_grade(asks):
    asks(lambda _: stubs.graded(()))
    assert judge.ask(AGENT, HANDLER) is None


def test_an_evaluation_is_graded_as_it_finishes(client, asks):
    """Five claims: one undecided, one the judge can't grade and three graded."""
    start(client, QUEUE)
    claims = details(client)["claims"]
    undecided, broken, *rest = (claim["claim_id"] for claim in claims)
    reasons = {c["handler_reason"]: c["claim_id"] for c in claims}
    levels = dict(zip(rest, [(1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)], strict=True))

    def answer(state):
        claim_id = reasons[state["handler"]["reason"]]
        if claim_id == broken:
            return httpx.Response(500, json={"error": {"code": 500, "message": "no"}})
        return stubs.graded(levels[claim_id], cost=0.5)

    asked = asks(answer)
    for claim_id in (broken, *rest):
        decide(client, claim_id, "decline")
        spend(client, claim_id, 0.002)
    assert finish(client).json()["status"] == "finished"
    assert len(asked) == 4
    shown = details(client)
    grades = {c["claim_id"]: c["grade"] for c in shown["claims"]}
    assert grades[undecided] == {
        "score": 0,
        "letter": "F",
        "same_grounds": 0,
        "same_section": 0,
        "cost": 0,
    }
    assert grades[broken] is None
    assert [grades[claim_id]["letter"] for claim_id in rest] == ["F", "C", "A"]
    assert shown["scores"]["grade"] == pytest.approx((0 + 0 + 1 + 3) / 4)
    assert (shown["judge_cost"], shown["cost"]) == (1.5, pytest.approx(0.008))
    [listed] = client.get("/api/evaluations").json()
    assert (listed["judge_cost"], listed["scores"]) == (1.5, shown["scores"])
    assert finish(client).status_code == 409


def test_the_judge_sees_the_handlers_reason_and_reference(client, asks):
    asked = asks(lambda _: stubs.graded())
    start(client, QUEUE)
    copy = details(client)["claims"][0]
    decide(client, copy["claim_id"], "decline")
    finish(client)
    label = key(QUEUE)[copy["copied_from"]]
    [request] = asked
    assert json.loads(request.content)["state"] == {
        "handler": {name: label[name] for name in ("decision", "reason", "reference")},
        "agent": {
            "decision": "decline",
            "reason": "The wording settles it.",
            "section": "Section 5, Baggage and Personal Effects",
        },
    }


def test_an_evaluation_with_no_graded_claims_has_no_grade(client, asks):
    asks(lambda _: httpx.Response(403, json=KEY_LIMIT))
    start(client, QUEUE)
    for claim in details(client)["claims"]:
        decide(client, claim["claim_id"], "decline")
    finish(client)
    shown = details(client)
    assert (shown["status"], shown["scores"]["grade"]) == ("finished", None)
    assert shown["judge_cost"] == 0


def test_the_judge_isnt_called_on_a_students_free_model(client, asks, monkeypatch):
    asked = asks(lambda _: stubs.graded())
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    start(client, QUEUE)
    decide(client, details(client)["claims"][0]["claim_id"], "decline")
    finish(client)
    assert (asked, details(client)["scores"]["grade"]) == ([], None)


def test_a_judge_that_never_answers_doesnt_hold_up_the_finish(
    client, asks, monkeypatch
):
    let_go = threading.Event()

    def never(_):
        let_go.wait(30)
        return stubs.graded()

    asks(never)
    monkeypatch.setattr(judge, "DEADLINE", 0.2)
    start(client, QUEUE)
    decide(client, details(client)["claims"][0]["claim_id"], "decline")
    began = time.monotonic()
    assert finish(client).json()["status"] == "finished"
    took = time.monotonic() - began
    let_go.set()
    assert took < 5
    grades = [claim["grade"] for claim in details(client)["claims"]]
    assert [grade and grade["letter"] for grade in grades] == [None, *"FFFF"]


def test_the_deadline_leaves_the_backend_time_to_answer():
    assert judge.DEADLINE + 5 <= 20


def test_a_stopped_evaluation_isnt_graded_and_only_a_dispatch_is_finished(client, asks):
    asked = asks(lambda _: stubs.graded())
    start(client, QUEUE)
    decide(client, details(client)["claims"][0]["claim_id"], "decline")
    refused = client.post("/api/runs/1/finish")
    assert (refused.status_code, "an evaluation" in refused.text) == (409, True)
    client.post("/api/runs/stop", json=WHY)
    assert finish(client).status_code == 409
    assert (asked, details(client)["scores"]["grade"]) == ([], None)
    client.post("/api/dispatches", json={"agents": 3})
    assert client.get("/api/evaluations/2").status_code == 404
