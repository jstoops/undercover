import pytest

from agent import __main__ as cli
from agent import harness


def test_reads_the_named_claim():
    assert cli.named_claim(["CLM-1005"]) == "CLM-1005"


def test_needs_a_claim(capsys):
    with pytest.raises(SystemExit):
        cli.named_claim([])
    assert "usage: uv run -m agent [-h] claim_id" in capsys.readouterr().err


@pytest.mark.parametrize("key", [None, ""])
def test_nothing_starts_without_the_key(monkeypatch, key):
    monkeypatch.delenv("UNDERCOVER_API_KEY", raising=False)
    if key is not None:
        monkeypatch.setenv("UNDERCOVER_API_KEY", key)
    with (
        pytest.raises(SystemExit, match="UNDERCOVER_API_KEY is missing"),
        harness.open_claim_agent(),
    ):
        pass
