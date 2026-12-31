"""The policy wording and the claims manual, which seeding loads from context/.

The agent reads them in the context layer. The app keeps them for the contents that end
the agent's instructions, and for the version in force.
"""

import re
from typing import Literal

from sqlalchemy import Connection, select

from backend.tables import documents

Document = Literal["policy_wording", "claims_manual"]
TITLES: dict[Document, str] = {
    "policy_wording": "policy wording",
    "claims_manual": "claims manual",
}
HEADING = re.compile(r"^## (\d+\. .+)$", re.MULTILINE)


def version_in_force(db: Connection, document: Document) -> str:
    """Return a document's version, which a decision made under it records."""
    version = select(documents.c.version).where(documents.c.document == document)
    return db.execute(version).scalar_one()


def contents(db: Connection) -> str:
    """List the numbered sections of both documents, without their text."""
    rows = db.execute(select(documents.c.document, documents.c.text))
    texts = {document: text for document, text in rows}
    parts = [
        f"## Contents of the {title}\n\n" + "\n".join(HEADING.findall(texts[document]))
        for document, title in TITLES.items()
    ]
    return "\n\n".join(parts) + "\n"
