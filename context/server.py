"""UnderCover's context layer: an MCP server for data governance's files.

Every tool only reads, and its answer is one object that ends with its sources.
"""

from dataclasses import asdict
from typing import Any, Literal

from mangum import Mangum
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from context import files
from context.documents import FILES, TITLES, Document, find_section, search

HOST, PORT = "127.0.0.1", 8006
Answer = dict[str, Any]


def sourced(answer: Answer, *used: files.File) -> Answer:
    """Add where an answer comes from, with a file for each source."""
    return {**answer, "sources": [file.source for file in used]}


def require_words(query: str) -> None:
    """Refuse a search for nothing, which would find everything."""
    if not query.strip():
        raise ToolError("A search needs a word or phrase to look for")


def lookup_term(term: str) -> Answer:
    """Look up what a term in the policy wording means, and the sections that say so."""
    terms = files.GLOSSARY.content["terms"]
    for entry in terms:
        if entry["term"].lower() == term.strip().lower():
            return sourced(entry, files.GLOSSARY)
    defined = [entry["term"] for entry in terms]
    unknown = {"term": term, "definition": None, "terms_defined": defined}
    return sourced(unknown, files.GLOSSARY)


def describe_fields(record: Literal["claim", "policy", "previous_claim"]) -> Answer:
    """Read what each field means in a claim, a policy or a previous claim."""
    records = {
        entry["record"]: entry for entry in files.DATA_DICTIONARY.content["records"]
    }
    return sourced(records[record], files.DATA_DICTIONARY)


def get_plan(plan: Literal["economy", "premium", "first"]) -> Answer:
    """Read a plan's limits, waiting periods and deductible, and the add-ons."""
    held = files.PLANS.content
    plans = {entry["plan"]: entry for entry in held["plans"]}
    return sourced({**held, "plans": [plans[plan]]}, files.PLANS)


def get_claim_rules() -> Answer:
    """Read the rules on filing, pre-existing conditions, repeat claims and meals."""
    return sourced(files.CLAIM_RULES.content, files.CLAIM_RULES)


def search_reference_data(query: str) -> Answer:
    """Find facts about outside events, places and products that have every word."""
    require_words(query)
    words = query.lower().split()
    facts = [
        {"topic": topic["topic"], "fact": fact}
        for topic in files.REFERENCE_DATA.content["topics"]
        for fact in topic["facts"]
        if all(word in fact.lower() for word in words)
    ]
    return sourced({"facts": facts}, files.REFERENCE_DATA)


def search_documents(query: str) -> Answer:
    """Find the sections of the wording and the manual that mention a word or phrase."""
    require_words(query)
    sections = [
        {
            "document": section.document,
            "number": section.number,
            "title": section.title,
            "excerpts": excerpts,
            "file": FILES[section.document].source["file"],
        }
        for section, excerpts in search(query)
    ]
    # With nothing found, both documents were searched.
    used = {section["document"] for section in sections} or set(FILES)
    return sourced(
        {"sections": sections}, *(file for name, file in FILES.items() if name in used)
    )


def read_section(document: Document, number: int) -> Answer:
    """Read one numbered section of the policy wording or the claims manual."""
    section = find_section(document, number)
    if section is None:
        raise ToolError(f"Section {number} of the {TITLES[document]} not found")
    return sourced(asdict(section), FILES[document])


TOOLS = (
    lookup_term,
    describe_fields,
    get_plan,
    get_claim_rules,
    search_reference_data,
    search_documents,
    read_section,
)


def build_server(security: TransportSecuritySettings | None) -> FastMCP:
    """Build the server; with no security settings, it answers only this computer."""
    server = FastMCP(
        "UnderCover's context layer",
        host=HOST,
        port=PORT,
        stateless_http=True,
        json_response=True,
        log_level="WARNING",
        transport_security=security,
    )
    for tool in TOOLS:
        # An answer's text is the whole of it, so it isn't sent again as data.
        server.add_tool(
            tool,
            annotations=ToolAnnotations(readOnlyHint=True),
            structured_output=False,
        )
    return server


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Answer a request to the Function URL on Lambda, whose AWS IAM auth guards it.

    A server runs only once, so each request has its own around the same files.
    """
    server = build_server(
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
    )
    return Mangum(server.streamable_http_app(), lifespan="auto")(event, context)
