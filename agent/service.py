"""The agent's web service, which picks a claim back up: uv run -m agent.service"""

import uvicorn
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI

from agent import api, harness

HOST, PORT = "127.0.0.1", 8002


def pay_if_owed(claim_id: str, claims: harness.ClaimAgent) -> None:
    """Carry on with a claim only if all it still needs is paying."""
    claim = api.get_claim(claim_id)
    if claim["status"] == "in_progress" and claim["decision"]:
        print(claims.work(claim), flush=True)


def create_app(claims: harness.ClaimAgent) -> FastAPI:
    """Build the service around the claim agent it runs."""
    app = FastAPI(title="The UnderCover Agent")

    @app.post("/claims/{claim_id}/resume", operation_id="resume_claim", status_code=202)
    def resume_claim(claim_id: str, background: BackgroundTasks) -> dict[str, str]:
        """Pick a signed-off claim back up, after answering."""
        background.add_task(pay_if_owed, claim_id, claims)
        return {"claim_id": claim_id}

    return app


if __name__ == "__main__":
    load_dotenv(override=True)
    with harness.open_claim_agent(harness.model()) as claims:
        uvicorn.run(create_app(claims), host=HOST, port=PORT)
