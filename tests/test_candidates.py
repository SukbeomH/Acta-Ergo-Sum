import json

import pytest

from acta.portfolio import candidates as c
from acta.portfolio.store import Conflict
from acta.portfolio.workspace import Portfolio
from tests.test_portfolio import project, resource, snapshot


@pytest.fixture
def sources(tmp_path):
    p = Portfolio.create(tmp_path / "portfolio", source=tmp_path / "source")
    items = []
    for i, name in enumerate(["AcmeCorp/NightVault", "PrivateLab/SecretEngine"]):
        repo = f"REPO_{i}"
        commit = resource(f"C_{i}", repo, name, visibility="private")
        commit.update(kind="commit", locator=f"https://github.com/{name}/commit/" + "a" * 40,
                      fields={"message": "Private source text"})
        other = commit | {"key": f"github:C_extra_{i}", "locator": f"https://github.com/{name}/commit/" + "b" * 40}
        items.extend([project(repo, name, "private"), commit, other,
                      resource(f"PR_{i}", repo, name, "Private request body", "private")])
    p.import_collection(snapshot(tmp_path, items), p.revision)
    rows = []
    for proj in p.projects():
        pid = proj["id"]
        p.select(pid, "local", "private", p.revision)
        ids = {e["kind"]: e["id"] for e in p.evidence(pid)}
        rows.append(dict(project_id=pid, evidence_ids=[ids["commit"], ids["pull_request"]],
                         kind="fallback", title="기본값 처리", problem="빈 입력 처리", solution="미설정 상태 구분",
                         validation="테스트 코드 확인", skills="입력 검증, 경계 조건", origin="rules",
                         file_indices=[0], test_indices=[1]))
    return p, rows


def test_aggregate_and_private_promotion(sources):
    p, rows = sources
    keys = c.save(p, rows, p.revision)
    revision = p.revision
    assert c.save(p, rows * 2, revision) == keys
    assert p.revision == revision
    assert len(c.groups(p)) == 2
    assert set(c.groups(p)[0]["candidate_ids"]) == set(keys)
    summaries = json.dumps(c.list_candidates(p))
    assert all(s not in summaries for s in ("github", "Private", "NightVault", "evidence_ids", "project_id"))
    detail = c.details(p, keys[0])
    assert detail["evidence_ids"] == rows[0]["evidence_ids"]
    assert detail["evidence"][1]["locator"].endswith("/pull/1")
    assert detail["test_indices"] == [1]
    cid = c.promote(p, keys[0], "입력 처리", "team", revision)
    assert c.promote(p, keys[0], "입력 처리", "team", p.revision) == cid
    with pytest.raises(ValueError):
        c.promote(p, keys[0], "다른 역할", "individual", p.revision)
    view = p.claim_review(cid)
    assert view["state"] == "draft"
    assert view["claim"]["disclosure"] == "private"
    assert view["claim"]["scope"] == "team" and not view["claim"]["result"]
    assert view["claim"]["evidence_ids"] == detail["evidence_ids"]
    assert c.promoted_fields(p.store.read()[1], cid)["validation"] == rows[0]["validation"]
    with pytest.raises(Conflict):
        c.promote(p, keys[0], "입력 처리", "individual", revision)
    c.save(p, [rows[0] | {"solution": "기본값 적용 기준 변경"}], p.revision)
    assert c.promoted_fields(p.store.read()[1], cid) == {}
    assert p.claim_review(cid)["claim"] == view["claim"]


def test_source_update_blocks_promotion_and_hides_stale_text(sources):
    p, rows = sources
    key, _ = c.save(p, rows, p.revision)
    p.edit_evidence(rows[0]["evidence_ids"][1], {"excerpt": "수정", "disclosure": "private"}, p.revision)
    assert not c.groups(p)
    detail = c.details(p, key)
    assert detail["state"] == "needs_review" and "solution" not in detail
    with pytest.raises(ValueError):
        c.promote(p, key, "입력 처리", "individual", p.revision)


def test_reject_invalid_or_unsafe_rows_atomically(sources):
    p, (row, other) = sources
    before = p.store.read()
    for invalid in ({"patch": "raw"}, {"solution": "AcmeCorp"}, {"title": "SecretEngine"},
                    {"validation": "https://example.org"}, {"problem": "50%"},
                    {"evidence_ids": ["missing"]}, {"evidence_ids": row["evidence_ids"][::-1]},
                    {"evidence_ids": [row["evidence_ids"][0], other["evidence_ids"][1]]},
                    {"file_indices": [False]}, {"test_indices": [-1]}, {"test_indices": []}, {"origin": "unknown"}):
        with pytest.raises(ValueError):
            c.save(p, [other, row | invalid], p.revision)
        assert before == p.store.read()
    p.apply_probe(row["evidence_ids"][0], {"at": "2026-11-08T00:00:00+00:00", "outcome": "failed"}, p.revision)
    with pytest.raises(ValueError):
        c.save(p, [row], p.revision)


@pytest.fixture
def sequence(sources):
    p, (row, other) = sources
    first, pr = row["evidence_ids"]
    second = next(e["id"] for e in p.evidence(row["project_id"]) if e["kind"] == "commit" and e["id"] != first)
    steps = [dict(evidence_id=first, file_indices=[0], test_indices=[]),
             dict(evidence_id=second, file_indices=[0], test_indices=[1])]
    return p, row | dict(origin="sequence", kind="sequence", evidence_ids=[first, second, pr], steps=steps), other


def test_sequence_trace_promotion_and_staleness(sequence):
    p, row, _ = sequence
    ids = row["evidence_ids"]
    key, = c.save(p, [row | {"evidence_ids": ids[:-1]}], p.revision)
    assert c.save(p, [row], p.revision) == [key]
    summary, = c.list_candidates(p)
    assert summary["file_count"] == 2 and summary["test_count"] == 1
    assert "steps" not in summary and "evidence_ids" not in summary
    assert c.details(p, key)["steps"] == row["steps"]
    cid = c.promote(p, key, "입력 처리", "individual", p.revision)
    assert p.claim_review(cid)["claim"]["evidence_ids"] == ids
    p.edit_evidence(ids[1], {"excerpt": "수정", "disclosure": "private"}, p.revision)
    assert c.list_candidates(p)[0]["state"] == "needs_review"
    assert not c.promoted_fields(p.store.read()[1], cid)


def test_sequence_rejects_bad_evidence_or_raw_fields(sequence):
    p, row, other = sequence
    first, second, pr = row["evidence_ids"]
    a, b = row["steps"]
    for patch in ({"steps": [b, a]}, {"steps": [a]}, {"steps": [a, b | {"patch": "raw"}]},
                  {"steps": [a, b | {"test_indices": [True]}]}, {"file_indices": [1]},
                  {"evidence_ids": [first, first, pr], "steps": [a, b | {"evidence_id": first}]},
                  {"evidence_ids": [first, second, other["evidence_ids"][1]]},
                  {"evidence_ids": [first, pr], "steps": [a, b | {"evidence_id": pr}]},
                  {"origin": "codex"}):
        with pytest.raises(ValueError):
            c.save(p, [row | patch], p.revision)


def test_codex_candidates_do_not_replace_original_sources(sequence):
    p, row, other = sequence
    entries = [row, other, row | dict(origin="codex", kind="codex_sequence"),
               other | dict(origin="codex", kind="codex_fallback")]
    assert len(c.save(p, entries, p.revision)) == 4
