"""The policy wording and the claims manual, in sections, and searching them."""

import re
from dataclasses import dataclass
from typing import Literal

from context.files import CLAIMS_MANUAL, POLICY_WORDING, File

Document = Literal["policy_wording", "claims_manual"]
FILES: dict[Document, File] = {
    "policy_wording": POLICY_WORDING,
    "claims_manual": CLAIMS_MANUAL,
}
TITLES: dict[Document, str] = {
    "policy_wording": "policy wording",
    "claims_manual": "claims manual",
}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
PARAGRAPHS = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Section:
    """One numbered section of a document."""

    document: Document
    number: int
    title: str
    text: str


def split(document: Document) -> list[Section]:
    """Split a document at its numbered headings, such as "## 7. Emergency Medical"."""
    parts = HEADING.split(FILES[document].content)[1:]
    return [
        Section(document=document, number=int(number), title=title, text=body.strip())
        for number, title, body in zip(
            parts[::3], parts[1::3], parts[2::3], strict=True
        )
    ]


SECTIONS = [section for document in FILES for section in split(document)]


def find_section(document: Document, number: int) -> Section | None:
    """Return a document's section by its number, or None."""
    for section in SECTIONS:
        if (section.document, section.number) == (document, number):
            return section
    return None


def search(query: str) -> list[tuple[Section, list[str]]]:
    """Find the sections with a phrase in their title or text, in any case.

    Each comes with the paragraphs that have the phrase.
    """
    wanted = query.lower()
    found = []
    for section in SECTIONS:
        paragraphs = PARAGRAPHS.split(section.text)
        excerpts = [text for text in paragraphs if wanted in text.lower()]
        if excerpts or wanted in section.title.lower():
            found.append((section, excerpts))
    return found
