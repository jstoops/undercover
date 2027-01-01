"""Each run's claim agents are built from the version the run uses."""

from langgraph.checkpoint.memory import InMemorySaver

from agent import api, dispatcher
from agent.harness import ClaimAgent
from agent.tests.stubs import ClaimStub, work_claim
from backend.db import engine
from backend.tables import claims
from backend.tests.stubs import start_dispatch
from backend.tests.test_configuration import add_version


def test_a_dispatch_works_with_the_current_versions_model_and_instructions(backend):
    add_version(2, instructions="Version two.", model="another/model", effort="none")
    with engine().begin() as db:
        others = claims.update().where(claims.c.claim_id != "CLM-1001")
        db.execute(others.values(status="left_for_handler"))
    asked, seen = [], []

    class Seeing(ClaimStub):
        def _generate(self, messages, *args, **kwargs):
            seen.append(messages[0].text)
            return super()._generate(messages, *args, **kwargs)

    def new_model(name, effort):
        asked.append((name, effort))
        return Seeing(actions={"CLM-1001": [("decline", 0)]})

    saver = InMemorySaver()
    agent = ClaimAgent(new_model=new_model, new_saver=lambda: saver, callbacks=[])
    dispatcher.work_run(start_dispatch(3), agent)
    assert api.get_claim("CLM-1001")["status"] == "decided"
    assert asked == [("another/model", "none"), ("openai/gpt-6-luna", "none")]
    assert {text.splitlines()[0] for text in seen} == {"Version two."}
    assert set(api.get_configuration()) == {
        "version",
        "instructions",
        "model",
        "effort",
    }


def test_one_claim_outside_a_run_uses_the_current_version(backend):
    add_version(2, model="another/model")
    asked, saver = [], InMemorySaver()

    def new_model(name, effort):
        asked.append(name)
        return ClaimStub(actions={"CLM-1001": [("decline", 0)]})

    agent = ClaimAgent(new_model=new_model, new_saver=lambda: saver, callbacks=[])
    assert work_claim("CLM-1001", agent) == "CLM-1001: decline"
    assert asked == ["another/model", "openai/gpt-6-luna"]
