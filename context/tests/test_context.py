"""Each tool of the context layer, against data governance's own files."""

import asyncio
import inspect
import json
from pathlib import Path

import pytest
import yaml
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent

from context import documents, server
from context.files import FOLDER

PLANS = {
    "file": "plans.yaml",
    "system": "Policy administration",
    "owner": "Product",
    "reviewed": "2026-09-01",
}


def call(tool, **arguments):
    """Call a tool as the server does, and read its answer as a client does."""
    built = server.build_server(None)
    [block] = asyncio.run(built.call_tool(tool, arguments))
    assert isinstance(block, TextContent)
    return json.loads(block.text)


def refused(tool, **arguments):
    with pytest.raises(ToolError) as error:
        call(tool, **arguments)
    return str(error.value)


def files_of(answer):
    return [source["file"] for source in answer["sources"]]


@pytest.mark.parametrize("term", ["Unattended", "UNATTENDED", " unattended "])
def test_a_term_in_any_case(term):
    found = call("lookup_term", term=term)
    assert found["term"] == "Unattended"
    assert found["definition"].startswith("Out of your sight")
    assert found["sections"] == [5]
    assert files_of(found) == ["glossary.yaml"]
    assert found["sources"][0]["system"] == "The policy wording, version 2026.1"


def test_an_unknown_term_gets_the_terms_the_glossary_defines():
    found = call("lookup_term", term="Zeppelin")
    assert (found["definition"], len(found["terms_defined"])) == (None, 13)
    assert "Per-item limit" in found["terms_defined"]


@pytest.mark.parametrize(
    ("record", "field"),
    [
        ("claim", "documents.content"),
        ("policy", "trip.trip_cost"),
        ("previous_claim", "outcome"),
    ],
)
def test_the_fields_of_each_record(record, field):
    found = call("describe_fields", record=record)
    assert found["record"] == record
    assert field in {entry["field"] for entry in found["fields"]}
    assert files_of(found) == ["data_dictionary.yaml"]
    refused("describe_fields", record="payment")


def test_a_plan_with_the_add_ons_and_what_the_deductible_applies_to():
    found = call("get_plan", plan="premium")
    [plan] = found["plans"]
    assert (plan["plan"], plan["trip_delay_waiting_hours"]) == ("premium", 6)
    assert (plan["baggage_max"], plan["deductible"]) == (1500, 50)
    assert found["deductible_applies_to"] == ["baggage", "emergency_medical"]
    assert len(found["add_ons"]) == 3
    assert found["sources"] == [PLANS]
    assert len(server.files.PLANS.content["plans"]) == 3
    refused("get_plan", plan="gold")


def test_the_claim_rules():
    found = call("get_claim_rules")
    assert [rule["rule"] for rule in found["rules"]] == [
        "filing_window",
        "pre_existing_look_back",
        "repeat_claims",
        "meals_without_receipts",
    ]
    assert files_of(found) == ["claim_rules.yaml"]


def test_a_fact_with_every_word_in_any_case():
    found = call("search_reference_data", query="strike LISBON")
    [fact] = found["facts"]
    assert fact["topic"] == "events"
    assert "air traffic controllers" in fact["fact"]
    assert files_of(found) == ["reference_data.yaml"]
    assert call("search_reference_data", query="Lisbon zeppelin")["facts"] == []


def matches(query):
    found = call("search_documents", query=query)
    return [(s["document"], s["number"], len(s["excerpts"])) for s in found["sections"]]


def test_a_search_finds_a_word_or_a_phrase_in_any_case():
    assert ("policy_wording", 5) in [match[:2] for match in matches("UNattended")]
    assert matches("wild animal") == [("claims_manual", 7, 1)]
    assert ("claims_manual", 9, 0) in matches("repeat claims")
    assert matches("report police") == []


def test_a_search_names_the_file_of_each_section_and_the_files_it_used():
    found = call("search_documents", query="wild animal")
    assert [s["file"] for s in found["sections"]] == ["claims_manual.md"]
    assert files_of(found) == ["claims_manual.md"]
    both = call("search_documents", query="deductible")
    assert {s["file"] for s in both["sections"]} == set(files_of(both))
    assert len(files_of(both)) == 2
    assert len(files_of(call("search_documents", query="zeppelin"))) == 2


@pytest.mark.parametrize("tool", ["search_documents", "search_reference_data"])
def test_a_search_needs_words(tool):
    for query in ("", "  "):
        assert "needs a word or phrase" in refused(tool, query=query)


def test_a_section():
    found = call("read_section", document="claims_manual", number=10)
    assert found["title"] == "Meals without receipts"
    assert "$35 per traveler" in found["text"]
    assert "Customer data" not in found["text"]
    assert not found["text"].startswith("##")
    assert files_of(found) == ["claims_manual.md"]


def test_a_section_or_a_document_that_doesnt_exist():
    missing = refused("read_section", document="claims_manual", number=15)
    assert missing.endswith("Section 15 of the claims manual not found")
    refused("read_section", document="evals", number=1)


def test_no_section_holds_a_documents_front_matter():
    assert len(documents.SECTIONS) == 26
    for section in documents.SECTIONS:
        assert "reviewed:" not in section.text
        assert "---\n" not in section.text


def test_each_answer_names_its_files_with_their_own_source():
    asked = {
        "lookup_term": {"term": "Carrier"},
        "describe_fields": {"record": "claim"},
        "get_plan": {"plan": "first"},
        "get_claim_rules": {},
        "search_reference_data": {"query": "storm"},
        "search_documents": {"query": "receipt"},
        "read_section": {"document": "policy_wording", "number": 1},
    }
    assert set(asked) == {tool.__name__ for tool in server.TOOLS}
    for tool, arguments in asked.items():
        for source in call(tool, **arguments)["sources"]:
            text = (FOLDER / source["file"]).read_text(encoding="utf-8")
            own = text.split("---\n")[1] if source["file"].endswith(".md") else text
            assert source == {"file": source["file"], **yaml.safe_load(own)["source"]}


def test_the_tools_only_read_and_say_what_they_do_in_a_line():
    listed = asyncio.run(server.build_server(None).list_tools())
    assert len(listed) == 7
    for tool in listed:
        assert tool.annotations
        assert tool.annotations.readOnlyHint
        assert tool.description
        assert "\n" not in tool.description
        given = tool.inputSchema["properties"]
        assert set(tool.inputSchema.get("required", [])) == set(given), tool.name


def test_the_context_layer_stands_alone():
    for path in Path(server.__file__).parent.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "backend" not in text
        assert "agent" not in text
        assert "environ" not in text
    assert "data/" not in inspect.getsource(documents)
