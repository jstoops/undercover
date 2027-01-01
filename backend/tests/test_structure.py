"""The backend keeps to docs/CODE_STANDARDS.md: one way to do each thing."""

import re
from pathlib import Path

SOURCE = {
    path.name: path.read_text(encoding="utf-8")
    for path in Path(__file__).parent.parent.glob("*.py")
}


def homes(pattern):
    """The modules that match a pattern, once for each match."""
    return [name for name, text in SOURCE.items() for _ in re.findall(pattern, text)]


def test_a_claims_status_changes_in_one_place():
    assert homes(r"\bstatus=") == ["claims.py"]
    assert homes(r"update\(claims\)") == ["claims.py"]


def test_the_answer_key_has_one_reader():
    assert set(homes(r"handler_decisions")) == {
        "evaluations.py",
        "seed.py",
        "tables.py",
    }
    assert set(homes(r"evals/")) == {"seed.py"}


def test_the_judge_is_called_in_one_place():
    assert set(homes(r"OpenRouter\(|decisions\.create")) == {"judge.py"}
    assert set(homes(r"OPENROUTER")) == {"judge.py"}


def test_model_name_is_read_in_one_place():
    assert homes(r"getenv\(\"MODEL_NAME|environ.*MODEL_NAME") == ["settings.py"]


def test_the_agents_version_holds_no_scores():
    text = SOURCE["configuration.py"]
    assert not re.search(r"scoring|evaluations|grade", text)


def test_one_way_to_reach_the_database_and_the_agent():
    assert set(homes(r"create_engine\(")) == {"db.py"}
    assert set(homes(r"httpx\.Client\(")) == {"agent_service.py"}
    assert set(homes(r"boto3")) == {"agent_service.py"}
    callers = homes(r"agent_service\.(?:ask|resume_claim)\b")
    assert set(callers) == {"claims.py", "starts.py"}
    assert homes(r"sqlite3|\btext\(") == []
    assert homes(r"execute\(\s*f?\"") == []


def test_the_backend_runs_without_the_agents_code():
    assert homes(r"(?:from|import) agent\b") == []


def test_only_seeding_reads_data_governances_files():
    assert set(homes(r"\"context\"")) == {"seed.py"}
    assert homes(r"plans\.json|policy_wording\.md|claims_manual\.md") == []
    assert homes(r"import context\b|from context[. ]") == []
