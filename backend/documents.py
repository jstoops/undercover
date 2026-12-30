"""The policy wording and the claims manual, split into their numbered sections."""

import re
from typing import Literal

from backend.db import DATA
from backend.models import Section, SectionMatch

Document = Literal["policy_wording", "claims_manual"]
FILES: dict[Document, str] = {
    "policy_wording": "policy_wording.md",
    "claims_manual": "claims_manual.md",
}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
TITLES: dict[Document, str] = {
    "policy_wording": "policy wording",
    "claims_manual": "claims manual",
}
PARAGRAPHS = re.compile(r"\n\s*\n")


def sections(document: Document) -> list[Section]:
    """Split a document at its numbered headings, such as "## 7. Emergency Medical"."""
    text = (DATA / FILES[document]).read_text(encoding="utf-8")
    parts = HEADING.split(text)[1:]
    return [
        Section(document=document, number=int(number), title=title, text=body.strip())
        for number, title, body in zip(
            parts[::3], parts[1::3], parts[2::3], strict=True
        )
    ]


def search(query: str) -> list[SectionMatch]:
    """Find the sections with a word or phrase in their title or text, in any case."""
    wanted = query.lower()
    matches = []
    for document in FILES:
        for section in sections(document):
            paragraphs = PARAGRAPHS.split(section.text)
            excerpts = [text for text in paragraphs if wanted in text.lower()]
            if excerpts or wanted in section.title.lower():
                found = section.model_dump(exclude={"text"})
                matches.append(SectionMatch(**found, excerpts=excerpts))
    return matches


def contents() -> str:
    """List the numbered sections of both documents, without their text."""
    parts = []
    for document, title in TITLES.items():
        lines = [f"{section.number}. {section.title}" for section in sections(document)]
        parts.append(f"## Contents of the {title}\n\n" + "\n".join(lines))
    return "\n\n".join(parts) + "\n"
