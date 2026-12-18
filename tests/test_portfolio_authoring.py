import json

import pytest

from acta.portfolio.workspace import Portfolio
from acta.portfolio.render import render_preview
from tests.test_portfolio import workspace, contribution, confirmed, resource, project, snapshot
from tests.test_portfolio_cli import invoke


def pending(p):
    pid = p.projects()[0]['id']
    p.select(pid, 'Relevant', 'needs_review', p.revision)
    eid = next(e['id'] for e in p.evidence(pid) if e['kind'] == 'pull_request')
    cid = p.edit_claim(pid, contribution(eid), p.revision)
    return pid, eid, cid


def test_unreviewed_draft_cli_and_edit_round_trip(workspace, tmp_path):
    p = workspace
    pid, eid, cid = pending(p)
    assert invoke(p.path, 'draft', 'create', '--project', pid).exit_code == 1
    result = invoke(p.path, 'draft', 'create', '--project', pid, '--unreviewed', '--claim', cid)
    assert result.exit_code == 0, result.output
    did = result.output.strip()
    view = p.draft_preview(did)
    assert view['blocks'][0]['claims'][0]['materials']['problem'] == 'Repeated lookups'
    original = p.store.read()
    out = tmp_path / 'preview.md'
    result = invoke(p.path, 'draft', 'preview', did, '--output', str(out), '--materials')
    assert result.exit_code == 0, result.output
    assert 'https://github.com/alice/demo/pull/1' in out.read_text()
    assert p.store.read() == original
    assert invoke(p.path, 'draft', 'preview', did, '--output', str(out)).exit_code == 1
    doc = json.loads(invoke(p.path, 'draft', 'document', did).output)
    doc['blocks'][0]['text'] = 'Reused cached lookups.'
    path = tmp_path / 'edit.json'; path.write_text(json.dumps(doc))
    result = invoke(p.path, 'draft', 'edit', did, '--file', str(path))
    assert result.exit_code == 0, result.output
    after = p.draft_preview(did)
    assert after['blocks'][0]['bindings'] == view['blocks'][0]['bindings']
    assert 'Reused cached lookups.' in render_preview(after, changes=True)
    assert 'Implemented cache to reuse lookups.' in render_preview(after, changes=True)
    assert invoke(p.path, 'draft', 'edit', did, '--file', str(path)).exit_code == 1
    assert p.claim_review(cid)['state'] == 'draft'
    with pytest.raises(ValueError): p.prepare_export(did)


def test_explicit_claim_selection_is_atomic(workspace):
    p = workspace
    pid, _, cid = pending(p)
    other = p.add_project('Other', p.revision)
    foreign = p.edit_claim(other, {'role': 'author', 'statement': 'Other'}, p.revision)
    for ids in ([cid, 'missing'], [foreign]):
        before = p.store.read()
        with pytest.raises(ValueError): p.create_draft(pid, p.revision, unreviewed=True, claim_ids=ids)
        assert before == p.store.read()
    p.reject_claim(cid, p.revision)
    with pytest.raises(ValueError): p.create_draft(pid, p.revision, unreviewed=True, claim_ids=[cid])


def test_preview_keeps_bound_claim_and_marks_changed_block(workspace, tmp_path):
    p = workspace
    pid, eid, cid = confirmed(p)
    second = p.edit_claim(pid, contribution(eid), p.revision)
    view = p.claim_review(second); p.confirm_claim(second, view['revision'], view['digest'])
    did = p.create_draft(pid, p.revision)
    view = p.draft_review(did); p.confirm_draft(did, view['revision'], view['digest'])
    payload = contribution(eid); payload['statement'] = 'Changed claim'
    p.edit_claim(pid, payload, p.revision, claim_id=cid)
    view = p.draft_preview(did)
    by_claim = {b['claims'][0]['id']: b for b in view['blocks']}
    assert by_claim[cid]['needs_review'] and not by_claim[second]['needs_review']
    assert by_claim[cid]['claims'][0]['materials']['statement'] == 'Implemented cache to reuse lookups.'
    assert by_claim[cid]['claims'][0]['changed']
    p.import_collection(snapshot(tmp_path, [project(), resource(body='Changed evidence')], token='new'), p.revision)
    assert all(b['needs_review'] for b in p.draft_preview(did)['blocks'])


def test_edit_file_rejects_invalid_revision_and_explicit_mismatch(workspace, tmp_path):
    p = workspace
    pid, _, cid = pending(p)
    did = p.create_draft(pid, p.revision, unreviewed=True)
    path = tmp_path / 'edit.json'
    before = p.store.read()
    for proposal in ([], {'workspace_revision': True}, {'workspace_revision': '1'}):
        path.write_text(json.dumps(proposal))
        assert invoke(p.path, 'draft', 'edit', did, '--file', str(path)).exit_code == 1
    doc = p.draft_document(did); doc['blocks'][0]['text'] = 'Changed text'
    path.write_text(json.dumps(doc))
    assert invoke(p.path, 'draft', 'edit', did, '--file', str(path), '--revision', str(p.revision - 1)).exit_code == 1
    assert p.store.read() == before


@pytest.mark.parametrize("text", ["응답 시간 50% 단축", "처리량 2배로 증가", "평균 지연 30ms로 개선"])
def test_draft_cannot_introduce_unmeasured_performance(workspace, text):
    pid, _, _ = confirmed(workspace)
    did = workspace.create_draft(pid, workspace.revision)
    doc = workspace.draft_document(did)
    doc["blocks"][0]["text"] = text
    workspace.edit_draft(did, doc, workspace.revision)
    view = workspace.draft_review(did)
    with pytest.raises(ValueError, match="measurement"):
        workspace.confirm_draft(did, view["revision"], view["digest"])


@pytest.mark.parametrize("block", [None, {"id": []}, {"disclosure": []}, {"id": "private identifier"}])
def test_invalid_draft_block_does_not_change_workspace(workspace, block):
    pid, _, _ = confirmed(workspace)
    did = workspace.create_draft(pid, workspace.revision)
    doc = workspace.draft_document(did)
    doc["blocks"][0] = None if block is None else doc["blocks"][0] | block
    before = workspace.store.read()
    with pytest.raises(ValueError):
        workspace.edit_draft(did, doc, workspace.revision)
    assert before == workspace.store.read()


def test_measured_claim_and_draft_require_the_same_value_and_unit(workspace):
    pid, eid, cid = confirmed(workspace)
    claim = contribution(eid)
    claim.update(statement="지연 시간 20ms", result_kind="measured",
                 metrics=[{"value": 20, "unit": "ms", "period": "April", "method": "benchmark", "evidence_ids": [eid]}])
    workspace.edit_claim(pid, claim, workspace.revision, claim_id=cid)
    workspace.confirm_claim(cid, workspace.revision, workspace.claim_review(cid)["digest"])
    did = workspace.create_draft(pid, workspace.revision)
    workspace.confirm_draft(did, workspace.revision, workspace.draft_review(did)["digest"])
    assert "20ms" in workspace.prepare_export(did).document
    for unsupported in ("20%", "30ms"):
        doc = workspace.draft_document(did)
        doc["blocks"][0]["text"] = unsupported
        workspace.edit_draft(did, doc, workspace.revision)
        with pytest.raises(ValueError, match="measurement"):
            workspace.confirm_draft(did, workspace.revision, workspace.draft_review(did)["digest"])
        claim["statement"] = unsupported
        workspace.edit_claim(pid, claim, workspace.revision, claim_id=cid)
        with pytest.raises(ValueError, match="Measurement"):
            workspace.confirm_claim(cid, workspace.revision, workspace.claim_review(cid)["digest"])
        claim["statement"] = "지연 시간 20ms"
        workspace.edit_claim(pid, claim, workspace.revision, claim_id=cid)
        workspace.confirm_claim(cid, workspace.revision, workspace.claim_review(cid)["digest"])


def test_editor_file_cannot_replace_a_different_draft(workspace, tmp_path):
    pid, _, _ = confirmed(workspace)
    first = workspace.create_draft(pid, workspace.revision)
    other = workspace.create_draft(pid, workspace.revision)
    doc = workspace.draft_document(first)
    del doc["blocks"][0]["id"]
    doc["blocks"][0]["text"] = "Private first draft"
    file = tmp_path / "edit.json"
    file.write_text(json.dumps(doc))
    before = workspace.store.read()
    result = invoke(workspace.path, "draft", "edit", other, "--file", str(file))
    assert result.exit_code == 1
    assert workspace.store.read() == before


@pytest.mark.parametrize("outcome", ["failed", "not_resolvable"])
def test_probe_problem_blocks_public_draft_export(workspace, outcome):
    pid, eid, _ = confirmed(workspace)
    did = workspace.create_draft(pid, workspace.revision)
    workspace.confirm_draft(did, workspace.revision, workspace.draft_review(did)["digest"])
    workspace.apply_probe(eid, {"outcome": outcome, "at": "2026-11-07T00:00:00+00:00"}, workspace.revision)
    with pytest.raises(ValueError):
        workspace.prepare_export(did)


def test_empty_digest_cannot_bypass_human_approval(workspace):
    pid, _, cid = pending(workspace)
    result = invoke(workspace.path, "claim", "review", cid, "--approve", "")
    assert result.exit_code == 1
    assert workspace.claim_review(cid)["state"] == "draft"
    workspace.confirm_claim(cid, workspace.revision, workspace.claim_review(cid)["digest"])
    did = workspace.create_draft(pid, workspace.revision)
    assert invoke(workspace.path, "draft", "review", did, "--approve", "").exit_code == 1
    assert workspace.draft_review(did)["blocking"]
