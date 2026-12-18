import pytest

from acta.portfolio.priority import assess


def row(kind, *, pr=False, tests=False, commits=1):
    candidate = dict(kind=kind, evidence_ids=[f"private-{n}" for n in range(commits + pr)],
                     test_indices=[0] if tests else [], title="private", solution="private")
    if commits > 1:
        candidate["steps"] = [{"evidence_id": k} for k in candidate["evidence_ids"][:commits]]
    return candidate


@pytest.mark.parametrize("kind,score", [
    ("missing_guard", 0), ("unrecognized", 0), ("codex_missing_guard", 0),
    ("explicit_default", 40), ("codex_replace_cleanup", 40), ("finite_guard", 40),
    ("model", 25), ("codex_model", 25), ("codex_discovery", 25),
])
def test_specificity_and_partial(kind, score):
    candidate = row(kind, pr=True)
    result = assess(candidate)
    assert result["score"] == score + 15
    assert "private" not in str(result)
    assert assess(candidate, partial=True)["score"] == max(0, score - 5)
    assert assess(candidate, partial=True)["cautions"] != result["cautions"]


def test_sequence_does_not_mistake_second_commit_for_pr():
    assert assess(row("sequence", commits=2))["score"] == 45
    assert assess(row("codex_sequence", commits=3, pr=True, tests=True))["score"] == 65
    assert assess(row("sequence", commits=2)) == assess(row("sequence", commits=100))


def test_related_call_outranks_cooccurrence_and_content_length_is_irrelevant():
    related = row("cancel_pending", tests=True, pr=True)
    result = assess(related)
    assert result["score"] == 80
    assert "관련 함수" in str(result["reasons"])
    assert "미확인" in str(result["cautions"])
    assert assess(related | dict(solution="private" * 200, test_indices=list(range(100)))) == result
    cooccurrence = assess(row("codex_discovery", tests=True, pr=True))
    assert cooccurrence["score"] == 45
    assert "관련성" in str(cooccurrence["cautions"])
