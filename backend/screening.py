"""What the security check runs on, apart from the versions the improver changes."""

from pathlib import Path

from fastapi import APIRouter

from backend.auth import AGENT_ONLY
from backend.models import ModelChoice, ScreeningBrief
from backend.settings import runs_on

INSTRUCTIONS = Path(__file__).parent / "instructions" / "screening.md"
CHECKS_MODEL = ModelChoice(model="openai/gpt-6-luna", effort="none")

agent_routes = APIRouter(dependencies=AGENT_ONLY)


@agent_routes.get("/screening", operation_id="get_screening")
def get_screening() -> ScreeningBrief:
    """Read the security check's instructions, its model and its effort."""
    return ScreeningBrief(
        instructions=INSTRUCTIONS.read_text(encoding="utf-8"),
        **runs_on(CHECKS_MODEL).model_dump(),
    )
