import json

from acta.portfolio import experience
from tests.test_portfolio import reviewed_draft, workspace
from tests.test_portfolio_cli import invoke


def run(p, *args, fails=False):
    result = invoke(p.path, "application", *args)
    assert result.exit_code == int(fails), (result.output, result.exception)
    return result.output


def new_job(p, tmp_path, title):
    path = tmp_path / "job.txt"
    path.write_text("SecretClient requirement\nNo matching material")
    return run(p, "add", "--title", title, "--job-file", str(path)).strip()


def link(p, tmp_path, key, items, fails=False):
    doc = json.loads(run(p, "document", key))
    doc["requirements"][0].update(items=items, partial=True)
    file = tmp_path / "edit.json"
    file.write_text(json.dumps(doc))
    run(p, "edit", key, "--file", str(file), fails=fails)
    return file


def test_distinct_applications_and_invalidation(workspace, tmp_path):
    p = workspace
    _, eid, _, did = reviewed_draft(p)
    block = p.draft_document(did)["blocks"][0]
    ref = {"draft_id": did, "block_id": block["id"]}
    a = new_job(p, tmp_path, "SecretEmployer")
    b = new_job(p, tmp_path, "Other")
    file = link(p, tmp_path, a, [ref, ref])
    run(p, "edit", a, "--file", str(file), fails=True)
    assert [x["status"] for x in json.loads(run(p, "gaps", a))] == ["partial", "unverified"]
    run(p, "preview", b, fails=True)
    preview = run(p, "preview", a)
    assert preview.count(block["text"]) == 1 and "Secret" not in preview and "matching" not in preview
    dest = tmp_path / "out"
    run(p, "export", a, "--output", str(dest))
    assert (dest / "application.md").read_text() == preview
    run(p, "export", a, "--output", str(dest), fails=True)
    p.edit_evidence(eid, {"disclosure": "private"}, p.revision)
    assert json.loads(run(p, "gaps", a))[0]["status"] == "needs_review"
    run(p, "export", a, "--output", str(tmp_path / "failed"), fails=True)
    assert not (tmp_path / "failed").exists()


def test_application_uses_only_approved_experience(workspace, tmp_path):
    p = workspace
    _, _, cid, _ = reviewed_draft(p)
    key = new_job(p, tmp_path, "SecretEmployer")
    exp = experience.create(p, cid, p.revision)
    content = {"title": "중복 조회 개선", "problem": "반복 조회", "role": "서버 개발",
               "solution": "공통 결과를 캐시에 저장했습니다."}
    experience.edit(p, exp, content, p.revision)
    item = {"experience_id": exp}
    link(p, tmp_path, key, [item], fails=True)
    view = experience.inspect(p, exp)
    experience.confirm(p, exp, p.revision, view["digest"])
    link(p, tmp_path, key, [item])
    text = run(p, "preview", key)
    assert "중복 조회 개선" in text and not any(s in text for s in ["alice", "demo", "Secret", exp, cid])
    experience.edit(p, exp, dict(content, title="조회 개선"), p.revision)
    run(p, "preview", key, fails=True)
    experience.confirm(p, exp, p.revision, experience.inspect(p, exp)["digest"])
    run(p, "preview", key, fails=True)
    link(p, tmp_path, key, [item])
    assert "중복 조회 개선" not in run(p, "preview", key)


def test_selected_block_only_and_atomic_mapping(workspace, tmp_path):
    p = workspace
    _, _, cid, did = reviewed_draft(p)
    document = p.draft_document(did)
    document["blocks"].append({"text": "Second approved statement", "claim_ids": [cid], "disclosure": "public"})
    p.edit_draft(did, document, p.revision)
    view = p.draft_review(did)
    p.confirm_draft(did, p.revision, view["digest"])
    first, second = p.draft_document(did)["blocks"]
    key = new_job(p, tmp_path, "Example")
    ref = {"draft_id": did, "block_id": second["id"]}
    link(p, tmp_path, key, [ref])
    link(p, tmp_path, key, [ref, dict(ref, block_id="missing")], fails=True)
    output = run(p, "preview", key)
    assert first["text"] not in output and second["text"] in output
    link(p, tmp_path, key, [ref, dict(ref, block_id=first["id"])])
    output = run(p, "preview", key)
    assert output.index(second["text"]) < output.index(first["text"])


def test_editor_file_cannot_replace_a_different_application(workspace, tmp_path):
    first = new_job(workspace, tmp_path, "Example")
    other = new_job(workspace, tmp_path, "Other")
    path = tmp_path / "map.json"
    doc = json.loads(run(workspace, "document", first))
    doc["requirements"][0]["text"] = "Private first job"
    path.write_text(json.dumps(doc))
    before = workspace.store.read()
    run(workspace, "edit", other, "--file", str(path), fails=True)
    assert workspace.store.read() == before
