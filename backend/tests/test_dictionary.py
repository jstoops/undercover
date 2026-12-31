"""Our names are the ones data governance's data dictionary gives."""

from pathlib import Path
from typing import get_args

import yaml

from backend.models import Status

FILE = Path(__file__).parents[2] / "context" / "data_dictionary.yaml"


def claim_fields():
    """The dictionary's fields for a claim, by name."""
    records = yaml.safe_load(FILE.read_text(encoding="utf-8"))["records"]
    [claim] = [record for record in records if record["record"] == "claim"]
    return {field["field"]: field for field in claim["fields"]}


def test_a_claims_statuses_are_the_dictionarys():
    assert list(get_args(Status)) == claim_fields()["status"]["values"]
