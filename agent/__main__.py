"""Work the claims queue.

uv run -m agent works every waiting claim, uv run -m agent --cap 5 works up to
five, and uv run -m agent CLM-1001 works one claim. Each carries on first with
what was stopped: a run with every claim left in progress, a named claim with
that claim alone.
"""

import argparse
import sys

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel

from agent import api, harness


def run(argv: list[str], model: BaseChatModel, claims: harness.ClaimAgent) -> None:
    """Run the queue agent on the queue, or the claim agent on one claim."""
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_id", nargs="?", help="work just this claim")
    parser.add_argument("--cap", type=int, help="work at most this many claims")
    args = parser.parse_args(argv)
    if args.claim_id:
        print(harness.work_claim(args.claim_id, claims))
        return
    for report in harness.pay_decided(claims):
        print(report, flush=True)
    stopped, waiting = len(api.stopped_claims()), len(api.waiting_claims())
    if stopped + waiting == 0:
        print("No claims are waiting.")
        return
    print(harness.run_queue(args.cap or stopped + waiting, model, claims))


if __name__ == "__main__":
    load_dotenv(override=True)
    with harness.checkpointer() as saver:
        chosen = harness.model()
        graph = harness.claim_graph(chosen, saver)
        run(sys.argv[1:], chosen, harness.ClaimAgent(graph, harness.tracing()))
