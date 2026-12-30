def found(client, query):
    matches = client.get("/api/documents/search", params={"query": query}).json()
    return [(m["document"], m["number"], len(m["excerpts"])) for m in matches]


def test_search_finds_a_word_or_a_phrase_in_any_case(client):
    assert ("policy_wording", 5) in [match[:2] for match in found(client, "UNattended")]
    assert found(client, "wild animal") == [("claims_manual", 7, 1)]
    assert found(client, "report police") == []
    assert found(client, "zeppelin") == []


def test_search_finds_a_title_with_no_excerpts(client):
    assert ("claims_manual", 9, 0) in found(client, "repeat claims")


def test_search_needs_a_query(client):
    empty = client.get("/api/documents/search", params={"query": ""})
    assert empty.status_code == 422
    assert client.get("/api/documents/search").status_code == 422


def test_the_agents_instructions_end_with_the_contents(client):
    [version] = client.get("/api/versions").json()
    for path in ("/api/configuration", "/api/versions/1"):
        instructions = client.get(path).json()["instructions"]
        contents = instructions.removeprefix(version["instructions"])
        assert contents.startswith(
            "\n## Contents of the policy wording\n\n1. Your plan"
        )
        assert "## Contents of the claims manual\n\n1. " in contents
        assert "7. Interpretation notes" in contents
    assert "## Contents" not in version["instructions"]


def test_read_a_section(client):
    section = client.get("/api/documents/claims_manual/sections/10").json()
    assert section["document"] == "claims_manual"
    assert section["title"] == "Meals without receipts"
    assert "$35 per traveler" in section["text"]
    assert "Customer data" not in section["text"]
    assert not section["text"].startswith("##")


def test_unknown_sections_and_documents(client):
    missing = client.get("/api/documents/claims_manual/sections/15")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Section 15 of the claims manual not found"
    assert client.get("/api/documents/evals/sections/1").status_code == 422


def test_the_whole_wording_is_no_longer_served(client):
    assert client.get("/api/policy_wording").status_code == 404
