"""The agent decides again on a claim that a handler sent back with a note."""

import json
import threading

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent import api, background, dispatcher
from agent.tests.stubs import (
    ClaimStub,
    StandInStore,
    calls,
    claim_agent,
    decision,
    reach,
    script,
    work_claim,
)
from backend.tests.stubs import start_dispatch

CLAIM, NOTE = "CLM-1003", "The deductible applies here. Look at section 1 again."


def decide(payout=3750, kind="approve"):
    return calls("record_decision", decision(kind, payout), f"{kind}-{payout}")


def send_back(backend, claim_id=CLAIM, note=NOTE):
    sent = backend.post(f"/api/claims/{claim_id}/send-back", json={"note": note})
    assert sent.status_code == 200
    return sent.json()


def paused(backend, saver, store=None):
    """Work the claim until it waits for a handler."""
    work_claim(CLAIM, claim_agent(script(decide()), saver, store=store))
    assert api.get_claim(CLAIM)["status"] == "waiting_for_sign_off"


def resumed(monkeypatch, saver, *replies, **given):
    """An agent in another process, whose model gives these replies."""
    model = script(*replies)
    claims = claim_agent(model, saver, **given)
    reach(claims, monkeypatch)
    return model, claims


def test_the_agent_decides_again_and_is_paid_within_the_limit(backend, monkeypatch):
    saver, store = InMemorySaver(), StandInStore()
    paused(backend, saver, store)
    model, claims = resumed(monkeypatch, saver, decide(800), store=store)
    send_back(backend)
    after = api.get_claim(CLAIM)
    assert (after["status"], after["payment"]["amount"]) == ("decided", 800)
    assert after["payment"]["signed_off_by"] is None
    assert [sent["payout"] for sent in after["sent_back"]] == [3750]
    [*before, told] = model.seen[0]
    assert len(before) == 4  # The instructions, the request, its decision, the answer.
    assert told.type == "human"
    for words in (NOTE, "Dana Whitfield", "approve", "$3,750.00", "policy wording"):
        assert words in told.text
    assert len(store.saved) == 2
    assert "$800.00" in store.saved[1][1].text
    assert claims.open_thread(after, None).is_paused() is False


def test_a_new_decision_over_the_limit_waits_again(backend, monkeypatch):
    saver = InMemorySaver()
    paused(backend, saver)
    model, _ = resumed(monkeypatch, saver, decide(3700), decide(0, "decline"))
    send_back(backend)
    assert api.get_claim(CLAIM)["status"] == "waiting_for_sign_off"
    send_back(backend, note="Still too much.")
    after = api.get_claim(CLAIM)
    assert (after["status"], after["decision"]["decision"]) == ("decided", "decline")
    assert [sent["note"] for sent in after["sent_back"]] == [NOTE, "Still too much."]
    assert "Still too much." in model.seen[1][-1].text
    assert after["payment"] is None


def test_the_model_has_all_its_calls_again(backend, monkeypatch):
    saver = InMemorySaver()
    looks = [calls("get_claim", {}, str(n)) for n in range(29)]
    work_claim(CLAIM, claim_agent(script(*looks, decide()), saver))
    again = [calls("get_claim", {}, f"again-{n}") for n in range(29)]
    model, _ = resumed(monkeypatch, saver, *again, decide(800))
    send_back(backend)
    assert len(model.seen) == 30
    assert api.get_claim(CLAIM)["status"] == "decided"


def test_the_next_dispatch_works_a_send_back_the_agent_never_had(backend):
    """The backend's stand-in for the agent takes the request and does nothing."""
    saver = InMemorySaver()
    paused(backend, saver)
    send_back(backend)
    assert api.get_claim(CLAIM)["status"] == "sent_back"
    actions = {f"CLM-{n}": [("decline", 0)] for n in [*range(1001, 1026), 1901]}
    actions[CLAIM] = [("approve", 800)]
    seen = []

    class Watched(ClaimStub):
        def _generate(self, messages, *args, **kwargs):
            seen.append(messages[-1].text)
            return super()._generate(messages, *args, **kwargs)

    claims = claim_agent(Watched(actions=actions), saver)
    dispatcher.work_run(start_dispatch(5), claims)
    after = api.get_claim(CLAIM)
    assert (after["status"], after["payment"]["amount"]) == ("decided", 800)
    assert len([text for text in seen if NOTE in text]) == 1


def test_an_agent_stopped_before_it_read_the_note_carries_on_with_it(backend):
    saver = InMemorySaver()
    paused(backend, saver)
    send_back(backend)
    api.take_claim(CLAIM, resumes=False)  # And then it stopped.
    model = script(decide(800))
    assert work_claim(CLAIM, claim_agent(model, saver)).endswith("$800.00, paid")
    assert NOTE in model.seen[0][-1].text


def test_an_agent_stopped_before_it_paused_still_reads_the_note(backend, monkeypatch):
    saver, real = InMemorySaver(), api.get_claim

    def stop(claim_id):
        claim = real(claim_id)
        if claim["decision"]:
            raise KeyboardInterrupt
        return claim

    claims = claim_agent(script(decide()), saver)
    with monkeypatch.context() as stopped:
        stopped.setattr(api, "get_claim", stop)
        with pytest.raises(KeyboardInterrupt):
            work_claim(CLAIM, claims)
    send_back(backend)
    model = script(decide(800))
    work_claim(CLAIM, claim_agent(model, saver))
    assert NOTE in model.seen[0][-1].text
    assert api.get_claim(CLAIM)["payment"]["amount"] == 800


def test_a_second_try_starts_with_the_note_which_the_check_never_reads(
    backend, monkeypatch
):
    saver = InMemorySaver()
    paused(backend, saver)
    resumed(monkeypatch, saver)  # With no reply to give, its model fails.
    send_back(backend)
    failed = api.get_claim(CLAIM)
    assert (failed["status"], failed["failures"]) == ("waiting", 1)
    model = script(calls("get_claim", {}, "look"), decide(800))
    work_claim(CLAIM, claim_agent(model, saver))
    kinds = [message.type for message in model.seen[0]]
    assert kinds == ["system", "human", "human"]
    assert NOTE in model.seen[0][-1].text
    assert NOTE not in model.checked[0][1][1]
    read = json.loads(model.seen[1][-1].text)
    assert not {"sent_back", "held", "evaluation_id"} & set(read)


def test_a_claim_sent_back_as_its_thread_pauses_isnt_a_failure(backend, monkeypatch):
    """The handler answers before this process has read the claim's outcome."""
    real = api.finish_work

    def finish_work(work_id):
        real(work_id)
        send_back(backend)

    monkeypatch.setattr(api, "finish_work", finish_work)
    line = work_claim(CLAIM, claim_agent(script(decide())))
    assert line == "CLM-1003: sent back by a handler"
    after = api.get_claim(CLAIM)
    assert (after["status"], after["failures"]) == ("sent_back", 0)


def test_a_claim_being_resumed_is_left_alone(backend):
    saver = InMemorySaver()
    paused(backend, saver)
    send_back(backend)
    idle = claim_agent(script(), saver)
    taken = idle.take_answer(CLAIM)
    assert (taken["status"], taken["held"]) == ("in_progress", True)
    line = work_claim(CLAIM, idle)
    assert line == (
        "Claim CLM-1003 is already being worked on again, so there is nothing to do"
    )
    with pytest.raises(api.Refused):
        idle.take_answer(CLAIM)


def test_the_app_is_told_while_a_resume_goes_on(backend, monkeypatch):
    saver, told = InMemorySaver(), threading.Event()
    paused(backend, saver)
    real = api.keep_claim

    def keep_claim(claim_id):
        real(claim_id)
        told.set()

    class Slow(ClaimStub):
        def _generate(self, messages, *args, **kwargs):
            assert told.wait(10)
            return super()._generate(messages, *args, **kwargs)

    monkeypatch.setattr(background, "EVERY", 0.01)
    monkeypatch.setattr(api, "keep_claim", keep_claim)
    reach(claim_agent(Slow(actions={CLAIM: [("decline", 0)]}), saver), monkeypatch)
    send_back(backend)
    assert api.get_claim(CLAIM)["status"] == "decided"


def test_a_word_that_doesnt_get_through_stops_nothing(monkeypatch, caplog):
    tried = threading.Event()

    def fail():
        tried.set()
        raise RuntimeError("The app is away")

    monkeypatch.setattr(background, "EVERY", 0.01)
    with background.telling(fail):
        assert tried.wait(10)
        tried.clear()
        assert tried.wait(10)  # It goes on telling.
    assert "The app couldn't be told of the work" in caplog.text
