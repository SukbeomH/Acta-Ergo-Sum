from unittest.mock import patch

from typer.testing import CliRunner
import pytest

from acta.cli import app
from acta.portfolio import experience
from tests.test_portfolio import workspace


def start(p, answers):
    return CliRunner().invoke(app, ["portfolio", "--workspace", str(p.path), "experience", "start"], input=answers)


ANSWERS = "1\n1\n서버 개발\n2\n중복 조회\n결과를 재사용했습니다.\n\n"


def test_wizard_creates_only_private_claim_and_unapproved_experience(workspace):
    p = workspace
    result = start(p, ANSWERS + "y\n")
    assert result.exit_code == 0, (result.output, result.exception)
    assert p.projects()[0]["disclosure"] == "private"
    claim = p.claim_review(p.reviews()[0]["claim_id"])
    assert claim["state"] == "confirmed"
    assert claim["claim"]["scope"] == "team"
    assert claim["claim"]["statement"] == "결과를 재사용했습니다."
    assert claim["claim"]["disclosure"] == "private"
    view = experience.inspect(p, result.stdout.splitlines()[-1])
    assert view["state"] == "draft"
    assert view["content"]["problem"] == "중복 조회"
    assert "alice/demo" not in result.stdout


@pytest.mark.parametrize("answers", [ANSWERS + "n\n", "1\n1\n", ANSWERS.replace("재사용했습니다.", "50% 개선") + "y\n"])
def test_no_changes_when_wizard_cancelled_or_blocked(workspace, answers):
    before = workspace.store.read()
    start(workspace, answers)
    assert before == workspace.store.read()


def test_wizard_conflict_preserves_other_changes(workspace):
    def confirm(*args, **kwargs):
        workspace.add_project("Other", workspace.revision)
        return True

    with patch("typer.confirm", side_effect=confirm):
        result = start(workspace, ANSWERS)
    assert result.exit_code == 1 and "Workspace changed" in result.output
    assert any(row["name"] == "Other" for row in workspace.projects())
    assert not workspace.reviews()
