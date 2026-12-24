"""Each of the agent's jobs lives in one module, as docs/CODE_STANDARDS.md asks."""

import re
from pathlib import Path

import pytest

MODULES = sorted(Path(__file__).parent.parent.glob("*.py"))
HOMES = {
    "an HTTP client": ("httpx.Client", "api.py"),
    "a path in the backend's API": ('"/', "api.py"),
    "a web service": ("FastAPI(", "service.py"),
    "a tool": ("@tool", "tools.py"),
    "an agent": ("create_agent(", "harness.py"),
    "a graph": ("StateGraph(", "harness.py"),
    "the checkpointer": ("PostgresSaver(", "harness.py"),
    "a model": ("ChatOpenAI(", "harness.py"),
}


def source(module):
    """A module's text, without the paths that the agent's own service answers."""
    return re.sub(r"@app\.post\([^)]*\)", "", module.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("what", "marker", "home"), [(w, *h) for w, h in HOMES.items()]
)
def test_each_job_has_one_home(what, marker, home):
    found = [module.name for module in MODULES if marker in source(module)]
    assert found == [home], f"Only {home} should define {what}"


def test_the_agent_never_applies_the_limit():
    for module in MODULES:
        text = module.read_text(encoding="utf-8")
        assert "1000" not in text, module.name
        assert "1,000" not in text, module.name
        assert "needs_sign_off" not in text, module.name
