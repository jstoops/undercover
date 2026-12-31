"""Data governance's seven files, read once, each with the source it names."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

FOLDER = Path(__file__).parent
FRONT_MATTER = "---\n"


@dataclass(frozen=True)
class File:
    """A file's content, and where it comes from."""

    content: Any
    source: dict[str, str]


def make_file(name: str, source: dict[str, str], content: Any) -> File:
    """Put a file's name with the system, the owner and the review date it gives."""
    return File(content=content, source={"file": name, **source})


def read_yaml(name: str) -> File:
    """Read a YAML file, whose source is one of its entries."""
    content = yaml.safe_load((FOLDER / name).read_text(encoding="utf-8"))
    return make_file(name, content.pop("source"), content)


def read_document(name: str) -> File:
    """Read a Markdown document, whose source is in its front matter."""
    text = (FOLDER / name).read_text(encoding="utf-8")
    _, front_matter, body = text.split(FRONT_MATTER, 2)
    return make_file(name, yaml.safe_load(front_matter)["source"], body)


DATA_DICTIONARY = read_yaml("data_dictionary.yaml")
GLOSSARY = read_yaml("glossary.yaml")
PLANS = read_yaml("plans.yaml")
CLAIM_RULES = read_yaml("claim_rules.yaml")
REFERENCE_DATA = read_yaml("reference_data.yaml")
POLICY_WORDING = read_document("policy_wording.md")
CLAIMS_MANUAL = read_document("claims_manual.md")
