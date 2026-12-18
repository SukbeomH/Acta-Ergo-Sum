import json
from unittest.mock import patch

from typer.testing import CliRunner

from acta.cli import app
from acta.portfolio import experience
from tests.test_experience_store import private, approve


def run(p, *args, answers=None, ok=True):
    result = CliRunner().invoke(app, ["portfolio", "-w", str(p.path), "experience", *args], input=answers)
    assert (result.exit_code == 0) == ok, (result.output, result.exception)
    return result.output


def test_public_preview_review_and_stale_editor(private, tmp_path):
    p, cid, eid, key = private
    pid = p.projects()[0]["id"]
    ids = run(p, "discover", "--project", pid)
    assert eid in ids and cid in ids and "AcmeCorp" not in ids
    run(p, "preview", key, ok=False)
    run(p, "review", key, answers="y\nn\n", ok=False)
    run(p, "export", key, "--output", str(tmp_path / "blocked"), ok=False)
    assert not (tmp_path / "blocked").exists()
    doc = json.loads(run(p, "document", key))
    doc["content"]["title"] = "SecretOrders"
    file = tmp_path / "proposal.json"
    file.write_text(json.dumps(doc))
    run(p, "edit", key, "--file", str(file))
    assert "SecretOrders" not in run(p, "check", key, ok=False)
    run(p, "edit", key, "--file", str(file), ok=False)
    doc["workspace_revision"] = p.revision
    doc["content"]["title"] = "중복 조회 처리"
    file.write_text(json.dumps(doc))
    run(p, "edit", key, "--file", str(file))
    run(p, "check", key)
    run(p, "review", key, answers="y\ny\n")
    for fmt, name in [("portfolio", "experience"), ("resume", "resume"), ("interview", "interview")]:
        preview = run(p, "preview", key, "--format", fmt)
        run(p, "export", key, "--format", fmt, "--output", str(tmp_path / "bundle"))
        assert preview == (tmp_path / "bundle" / (name + ".md")).read_text()
        assert all(secret not in preview for secret in [cid, pid, eid, "AcmeCorp", "SecretOrders", "confidential"])


def test_polish_opt_in_and_scope(private):
    p, _, _, key = private
    args = ("polish", key, "--model", "test-model")
    with patch("acta.portfolio.polish.suggest") as api:
        run(p, *args, ok=False)
        approve(p, key)
        run(p, *args, answers="n\n", ok=False)
        api.assert_not_called()
        original = experience.inspect(p, key)["content"]
        api.return_value = original | {"title": "새 제목"}
        out = run(p, *args, answers="y\ny\n")
        req, _ = api.call_args.args
        assert json.JSONDecoder().raw_decode(out.split("\n", 1)[1])[0] == req
        assert json.loads(req["messages"][0]["content"].splitlines()[-1]) == original
        assert "AcmeCorp" not in out
        assert experience.inspect(p, key)["state"] == "needs_review"


def test_edit_document_cannot_target_another_experience(private, tmp_path):
    p, cid, _, first = private
    second = experience.create(p, cid, p.revision)
    doc = json.loads(run(p, "document", first))
    doc["content"]["title"] = "다른 초안"
    path = tmp_path / "edit.json"
    path.write_text(json.dumps(doc))
    before = p.revision
    run(p, "edit", second, "--file", str(path), ok=False)
    assert p.revision == before


def test_model_cannot_reintroduce_source_names(private, tmp_path):
    p, _, _, key = private
    approve(p, key)
    view = experience.inspect(p, key)
    proposal = view["content"] | {"solution": "SecretOrders 내부 로직"}
    with patch("acta.portfolio.polish.suggest", return_value=proposal):
        result = run(p, "polish", key, "--model", "example", answers="y\n", ok=False)
        assert "SecretOrders" not in result
    with patch("acta.portfolio.experience_analysis.analyze", return_value=proposal), \
            patch("acta.portfolio.cli.edit_text") as editor:
        result = run(p, "edit", key, "--model", str(tmp_path / "input.gguf"), ok=False)
        assert "SecretOrders" not in result
        editor.assert_not_called()
    assert experience.inspect(p, key) == view


def test_group_across_projects(private, tmp_path):
    p, _, _, key = private
    pid = p.add_project("AnotherOrganization", p.revision)
    p.select(pid, "Local", "private", p.revision)
    cid = p.edit_claim(pid, dict(scope="individual", role="backend", problem="slow reads", action="cache",
                                 statement="cache", manual_evidence={"excerpt":"private note"}), p.revision)
    p.confirm_claim(cid, p.revision, p.claim_review(cid)["digest"])
    other = experience.create(p, cid, p.revision)
    for item in [key, other]:
        experience.edit(p, item, experience.inspect(p, item)["content"] | {"skills":"API, 캐시"}, p.revision)
        approve(p, item)
    assert {g["skill"] for g in json.loads(run(p, "groups"))} == {"api", "캐시"}
    text = run(p, "preview", key, "--include", other)
    assert text.count("# 문제 해결 경험") == 2 and "AnotherOrganization" not in text
    p.reject_claim(cid, p.revision)
    assert json.loads(run(p, "groups")) == []
    run(p, "export", key, "--include", other, "--output", str(tmp_path / "blocked"), ok=False)
