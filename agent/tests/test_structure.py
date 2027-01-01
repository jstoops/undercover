"""Each of the agent's jobs lives in one module, as docs/CODE_STANDARDS.md asks."""

import re
from pathlib import Path

import pytest

FOLDER = Path(__file__).parent.parent
MODULES = sorted(FOLDER.glob("*.py"))
# What takes the improver's work, and records it when it breaks off.
STARTS = ("background.py", "operations.py")
HOMES = {
    "an HTTP client": ("httpx.Client", ["api.py"]),
    "an MCP client": ("MultiServerMCPClient(", ["mcp_calls.py"]),
    "the customers' memory": ("AgentCoreMemoryStore(", ["memory.py"]),
    "the Gateway's targets": ("undercover-", ["gateway.py"]),
    "the Gateway's signature": ("SigV4Auth", ["gateway.py"]),
    "a path in the backend's API": ('"/', ["api.py", "improver_api.py"]),
    "a web service": ("BedrockAgentCoreApp(", ["entrypoint.py"]),
    "AgentCore Identity": ("requires_api_key", ["startup.py"]),
    "a thread": (" Thread(", ["background.py"]),
    "a tool": ("@tool", ["improver.py", "tools.py"]),
    "a graph": ("StateGraph(", ["dispatcher.py", "harness.py"]),
    "the checkpointer": ("PostgresSaver(", ["harness.py"]),
    "a model": ("ChatOpenAI(", ["harness.py"]),
    "the security check's answer": ("model_validate", ["screening.py"]),
    "a ready-made agent": ("create_agent", ["improver.py"]),
}


def source(module):
    """A module's text."""
    return module.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("what", "marker", "homes"), [(w, *h) for w, h in HOMES.items()]
)
def test_each_job_has_its_home(what, marker, homes):
    found = [module.name for module in MODULES if marker in source(module)]
    assert found == homes, f"Only {homes} should define {what}"


def test_the_dispatcher_touches_the_claim_agent_in_one_place():
    text = (FOLDER / "dispatcher.py").read_text(encoding="utf-8")
    assert re.findall(r"harness.*", text) == ["harness import ClaimAgent, OutOfCredit"]
    assert re.findall(r"claims\.(\w+)", text) == ["run_claim"]


def test_the_claim_agent_never_reads_the_answer_key_or_a_score():
    improving = {"improver.py", "improver_api.py", *STARTS}
    for module in MODULES:
        if module.name not in improving:
            found = r"evals|handler_|\bscore|\bgrade\b|improver_api"
            assert not re.search(found, module.read_text(encoding="utf-8")), module.name


def test_only_the_improver_and_what_starts_it_reach_a_round():
    using = {m.name for m in MODULES if "improver_api" in source(m)}
    assert using == {"improver.py", *STARTS}


def test_the_agent_never_applies_the_limit():
    for module in MODULES:
        text = module.read_text(encoding="utf-8")
        assert "1000" not in text, module.name
        assert "1,000" not in text, module.name
        assert "needs_sign_off" not in text, module.name
