import json

from acta.portfolio import candidates
from acta.portfolio.shortlist import shortlist
from tests.test_candidates import sources
from tests.test_portfolio_cli import invoke


def test_read_only_group_preserves_projects_and_ranks_representative(sources):
    p, (first, second) = sources
    rows = [r | dict(kind="explicit_default") for r in (first, second)]
    keys = candidates.save(p, rows, p.revision, scan={
        "partial_commits": {r["evidence_ids"][0]: i == 0 for i, r in enumerate(rows)}})
    before = p.store.read()
    result = invoke(p.path, "experience", "shortlist", "--limit", "1", "--skill", "입력 검증")
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data == shortlist(p)
    group, = data["groups"]
    assert group["representative"]["id"] == keys[1]
    assert [item["score"] for item in group["members"]] == [80, 60]
    assert group["commit_count"] == group["project_count"] == 2
    assert all(term not in result.output for term in
               ["github", "NightVault", "SecretEngine", "project_id", "evidence_ids", "locator"])
    assert not shortlist(p, skill="동시성")["groups"]
    assert before == p.store.read()
    assert invoke(p.path, "experience", "shortlist", "--limit", "0").exit_code != 0
    cid = candidates.promote(p, keys[1], "검증", "individual", p.revision)
    assert p.claim_review(cid)["claim"]["evidence_ids"] == second["evidence_ids"]
    assert shortlist(p)["reviewed_hidden"] == 1 and not shortlist(p)["groups"]
    p.reject_claim(cid, p.revision)
    assert shortlist(p)["groups"][0]["representative"]["id"] == keys[0]
    reviewed = shortlist(p, include_reviewed=True)["groups"][0]
    assert reviewed["members"][0]["status"] == "rejected"


def test_stale_exclusion_and_deterministic_limit(sources):
    p, (first, second) = sources
    second = second | dict(solution="실패한 작업을 취소했습니다.", kind="cancel_pending")
    candidates.save(p, [first, second], p.revision)
    view = shortlist(p, limit=1)
    assert view["group_count"] == 2 and len(view["groups"]) == 1
    assert view["groups"][0]["representative"]["solution"] == second["solution"]
    assert "변경분 누락 여부 미확인" in view["groups"][0]["cautions"]
    p.edit_evidence(second["evidence_ids"][0], {"excerpt": "검토", "disclosure": "private"}, p.revision)
    result = shortlist(p)
    assert result["stale_excluded"] == 1
    assert result["candidate_count"] == 1 and second["solution"] not in str(result)


def test_reviewed_copy_is_not_counted_twice(sources):
    p, (first, _) = sources
    edited = first | dict(origin="codex", kind="codex_fallback", solution="검토한 문장")
    keys = candidates.save(p, [edited, first], p.revision)
    group, = shortlist(p)["groups"]
    assert group["commit_count"] == 1 and group["representative"]["id"] == keys[0]
    assert len(group["members"]) == 2
