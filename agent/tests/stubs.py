"""Stub models for the agent's tests, which never call a real model."""

import contextlib
import io
import json
import re
import time
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.base import BaseStore, PutOp, SearchItem, SearchOp

from agent import harness
from agent.entrypoint import create_app
from backend import agent_service
from backend.tests.stubs import API_KEY, calculated

REASON = "The delay was over the waiting period. The receipts total $420.00."
WHEN = datetime(2026, 12, 30, tzinfo=UTC)
AS_THE_APP = {"Authorization": f"Bearer {API_KEY}"}


def metered_message(message, tokens_in=100, tokens_out=20, cost=0.001):
    """Give a message the usage OpenRouter reports, unless its script set one."""
    usage = {"prompt_tokens": tokens_in, "completion_tokens": tokens_out, "cost": cost}
    message.response_metadata.setdefault("token_usage", usage)
    return message


def metered(result, tokens_in=100, tokens_out=20, cost=0.001):
    """Give a reply the usage OpenRouter reports, unless its script set one."""
    for generation in result.generations:
        metered_message(generation.message, tokens_in, tokens_out, cost)
    return result


def cut_off(message):
    """Make a reply one that reached the cap on its length."""
    message.response_metadata["finish_reason"] = "length"
    return message


def screening(found, reason="The claim describes a loss."):
    """The security check's answer, as its model writes it."""
    return json.dumps({"reason": reason, "instructions_found": found})


class Checks(BaseChatModel):
    """Answers the security check, which is all that asks for structured output.

    It also has a calculation on file for each approval, unless told not to, so that a
    script can go straight to its decision. An answer is the model's text or an error
    to raise. With none scripted, every claim passes, at no cost.
    """

    calculates: bool = True
    screenings: list[Any] = []
    checked: list[Any] = []
    check_cost: float = 0

    def ready(self, messages, result):
        """Keep the calculation an approval needs, and meter the reply."""
        for generation in result.generations:
            for call in generation.message.tool_calls:
                asked = call["args"]
                if self.calculates and asked.get("decision") == "approve":
                    [claim_id] = re.findall(r"CLM-\d+", messages[1].text)
                    calculated(claim_id, asked["payout"])
        return metered(result)

    def with_structured_output(self, schema, **kwargs):
        def answer(messages):
            self.checked.append(messages)
            said = self.screenings.pop(0) if self.screenings else screening(False)
            if isinstance(said, Exception):
                raise said
            raw = metered_message(AIMessage(content=said), cost=self.check_cost)
            try:
                return {"raw": raw, "parsed": json.loads(said)}
            except ValueError:
                return {"raw": raw, "parsed": None}

        return RunnableLambda(answer)


class StubModel(Checks, GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    errors: list[Any] = []
    seen: list[Any] = []
    bound: list[Any] = []

    def bind_tools(self, tools, **kwargs):
        self.bound.extend(tool.name for tool in tools)
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        if self.errors:
            raise self.errors.pop(0)
        return self.ready(messages, super()._generate(messages, *args, **kwargs))


def script(*replies, errors=(), **checks):
    """A stub that raises each of the errors in turn, then gives the replies."""
    return StubModel(messages=iter(replies), errors=list(errors), **checks)


class Trace(BaseCallbackHandler):
    """Stands in for Langfuse, which takes a session from top-level runs alone."""

    def __init__(self):
        self.sessions = {}

    def on_chain_start(
        self, serialized, inputs, *, parent_run_id=None, metadata=None, **kwargs
    ):
        if parent_run_id is None:
            found = metadata or {}
            tags = found.get("langfuse_tags")
            self.sessions[found.get("langfuse_session_id")] = tags


class StandInStore(BaseStore):
    """Keeps what is saved, and finds the memories it is given, or fails."""

    def __init__(self, found=(), error=None):
        self.found, self.error = list(found), error
        self.saved, self.searched = [], []

    def batch(self, ops) -> list[Any]:
        return [self.answer(op) for op in ops]

    async def abatch(self, ops) -> list[Any]:
        return self.batch(ops)

    def answer(self, op):
        if self.error:
            raise self.error
        if isinstance(op, PutOp) and op.value:
            self.saved.append((op.namespace, op.value["message"]))
            return None
        assert isinstance(op, SearchOp)
        self.searched.append((op.namespace_prefix, op.query))
        return [
            SearchItem(
                namespace=op.namespace_prefix,
                key=str(number),
                value={"content": text, "namespaces": [path]},
                created_at=WHEN,
                updated_at=WHEN,
            )
            for number, (path, text) in enumerate(self.found)
        ]


def claim_agent(model, saver=None, callbacks=(), store=None):
    """The claim agent on a stub model; two with one saver are two processes."""
    kept = saver or InMemorySaver()
    return harness.ClaimAgent(
        new_model=lambda name, effort: model,
        new_saver=lambda: kept,
        callbacks=list(callbacks),
        store=store,
    )


class AgentClient(TestClient):
    """The agent's app on these claim agents, and the backend's way to reach it.

    The backend's own calls come back once the work is done, so a test can go on.
    """

    def __init__(self, claims: Any = None, app=None):
        self.agent = app or create_app(lambda: contextlib.nullcontext(claims))
        super().__init__(self.agent)

    def ask(self, payload, headers=AS_THE_APP):
        """Send a payload, and come back while its work may still be going."""
        return super().post("/invocations", json=payload, headers=headers)

    def post(self, *args, **kwargs):
        answer = super().post(*args, **kwargs)
        if answer.json().get("accepted"):
            self.wait()
        return answer

    def ping(self):
        return self.get("/ping").json()["status"]

    def is_working(self):
        return self.agent.get_async_task_info()["active_count"] > 0

    def wait(self):
        """Wait for the work in the background to end."""
        late = time.monotonic() + 30
        while self.is_working():
            assert time.monotonic() < late, "The agent's work never ended"
            time.sleep(0.005)


def reach(claims, monkeypatch):
    """Have the backend reach an agent that runs on these claim agents."""
    agent = AgentClient(claims)
    monkeypatch.setattr(agent_service, "client", agent)
    return agent


def work_claim(claim_id, claims):
    """Work one claim outside a run, and return the line it prints."""
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        claims.run_claim(claim_id, None)
    return printed.getvalue().rstrip("\n")


def calls(name, args, call_id):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": call_id}]
    )


def decision(kind, payout):
    return {
        "decision": kind,
        "payout": payout,
        "reason": REASON,
        "section": "Section 3, Trip Delay",
    }


class ClaimStub(Checks):
    """A claim agent's model that decides each claim as scripted, an action a try.

    An action is an exception to raise or a (decision, payout) pair to record.
    """

    actions: dict[str, list[Any]]

    @property
    def _llm_type(self) -> str:
        return "claim-stub"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        last = messages[-1]
        if isinstance(last, ToolMessage):
            reply = AIMessage(content="Done.")
        else:
            claim_id = re.findall(r"CLM-\d+", last.text)[0]
            action = self.actions[claim_id].pop(0)
            if isinstance(action, Exception):
                raise action
            reply = calls("record_decision", decision(*action), "decide")
        generation = ChatGeneration(message=reply)
        return self.ready(messages, ChatResult(generations=[generation]))
