"""Our names are the ones data governance's data dictionary gives."""

from pathlib import Path
from typing import get_args

import yaml

from backend.models import Decision, DecisionKind, Status

FILE = Path(__file__).parents[2] / "context" / "data_dictionary.yaml"


def claim_fields():
    """The dictionary's fields for a claim, by name."""
    records = yaml.safe_load(FILE.read_text(encoding="utf-8"))["records"]
    [claim] = [record for record in records if record["record"] == "claim"]
    return {field["field"]: field for field in claim["fields"]}


def test_a_claims_statuses_are_the_dictionarys_and_sent_back():
    ours = [status for status in get_args(Status) if status != "sent_back"]
    assert ours == claim_fields()["status"]["values"]


def test_a_decision_record_has_the_dictionarys_fields():
    fields = claim_fields()
    named = {name.removeprefix("decision.") for name in fields if "decision." in name}
    # We keep a handler's sign-off beside the decision, which was made without it.
    assert named - set(Decision.model_fields) == {"signed_off_by", "signed_off_at"}
    assert list(get_args(DecisionKind)) == fields["decision.decision"]["values"]
