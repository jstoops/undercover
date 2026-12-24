import pytest

from agent import __main__ as cli


def test_reads_the_named_claim():
    assert cli.named_claim(["CLM-1005"]) == "CLM-1005"


def test_needs_a_claim(capsys):
    with pytest.raises(SystemExit):
        cli.named_claim([])
    assert "usage: uv run -m agent [-h] claim_id" in capsys.readouterr().err
