import json

import pytest

from acta.portfolio import candidates
from acta.portfolio.codex_review import apply_review, packet
from tests.test_candidates import sequence, sources


def test_packet_and_separate_review(sources):
    p, rows = sources
    candidates.save(p, rows, p.revision)
    exported = packet(p)
    entry = exported["candidates"][0]
    assert entry.keys() == {"id", "digest", "title", "problem", "solution", "skills"}
    assert all(s not in json.dumps(exported) for s in ("Private", "github", "NightVault", "SecretEngine"))
    patch = {"candidates": [entry | {"solution": "명시적으로 입력한 빈 값을 유지합니다."}]}
    key, = apply_review(p, patch)
    assert key != entry["id"]
    assert packet(p) == exported
    assert apply_review(p, patch) == [key]
    assert not p.store.read()[1]["claims"]
    original = candidates.details(p, entry["id"])
    result = candidates.details(p, key)
    assert result["origin"] == "codex"
    assert result["solution"] == patch["candidates"][0]["solution"]
    for field in ("evidence", "validation", "file_indices", "test_indices"):
        assert result[field] == original[field]


def test_review_rejects_invalid_input_atomically(sources):
    p, rows = sources
    candidates.save(p, rows, p.revision)
    first, last = packet(p)["candidates"]
    before = p.store.read()
    for bad in (first, None, last | {"digest": "old"}, last | {"id": []},
                last | {"solution": "NightVault 처리"}, last | {"solution": "변경률 50%"},
                last | {"title": "검토 https://example.org"}, last | {"problem": "x"},
                last | {"skills": None}, last | {"evidence_ids": []}):
        with pytest.raises(ValueError):
            apply_review(p, {"candidates": [first, bad]})
        assert p.store.read() == before


def test_modified_candidate_or_evidence_invalidates_packet(sources):
    p, rows = sources
    candidates.save(p, rows[:1], p.revision)
    old = packet(p)
    candidates.save(p, [rows[0] | {"title": "기본값 적용 기준"}], p.revision)
    with pytest.raises(ValueError):
        apply_review(p, old)
    updated = packet(p)
    p.edit_evidence(rows[0]["evidence_ids"][0], {"excerpt": "수정", "disclosure": "private"}, p.revision)
    assert packet(p) == {"candidates": []}
    with pytest.raises(ValueError):
        apply_review(p, updated)


def test_codex_preserves_local_sequence_steps(sequence):
    p, row, _ = sequence
    candidates.save(p, [row], p.revision)
    data = packet(p)
    entry, = data["candidates"]
    assert "steps" not in entry
    entry["solution"] = "초기 구현 이후 누락된 입력을 구분했습니다."
    key, = apply_review(p, data)
    trace = candidates.details(p, key)
    assert trace["kind"] == "codex_sequence"
    assert trace["steps"] == row["steps"]
    assert trace["evidence_ids"] == row["evidence_ids"]


def test_sequence_keeps_inference_label(sequence):
    p, row, _ = sequence
    candidates.save(p, [row | {"problem": "입력 누락을 막으려는 의도로 추정됩니다."}], p.revision)
    data = packet(p)
    data["candidates"][0]["problem"] = "입력 누락이 발생했습니다."
    with pytest.raises(ValueError, match="추정"):
        apply_review(p, data)
