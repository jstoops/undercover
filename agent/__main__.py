"""Work one claim, or carry on with it: uv run -m agent CLM-1001"""

import argparse
import sys

from dotenv import load_dotenv

from agent import harness


def named_claim(argv: list[str]) -> str:
    """Read the claim's id from the command line."""
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_id", help="the claim to work, such as CLM-1001")
    return parser.parse_args(argv).claim_id


if __name__ == "__main__":
    claim_id = named_claim(sys.argv[1:])
    load_dotenv(override=True)
    with harness.open_claim_agent(harness.model()) as claims:
        claims.run_claim(claim_id, None)
