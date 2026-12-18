import json

import pytest

from acta.portfolio import sequences
from tests.test_portfolio_cli import invoke
from tests.test_candidates import sequence, sources
from acta.portfolio import candidates


def change(sha, parent, code="if not valid: raise ValueError()", pr="p", day=1, test=False):
    files = [{"filename": "internal.py", "patch": "@@ -1 +1 @@\n+" + code}]
    if test:
        files.append({"filename": "test_private.py", "patch": "@@ -1 +1 @@\n+assert valid"})
    data = {"sha": sha, "parents": [{"sha": parent}], "files": files,
            "commit": {"message": "validate confidential", "committer": {"date": f"2026-03-{day:02}T10:00:00Z"}}}
    return sequences.step(data, sha, []) | {"pr": pr}


def test_chronology_uses_parents_and_retains_test_only_step():
    a = change("a", "root", "if value != expected: raise ValueError()", test=True)
    b = change("b", "a", "noop()", test=True)
    c = change("c", "b", "if not isinstance(value, str): raise TypeError()", test=True)
    row, = sequences.extract("project", [c, a, b])
    assert row["evidence_ids"] == ["a", "b", "c", "p"]
    assert row["steps"][1]["file_indices"] == []
    text = row["solution"]
    assert text.index("비교") < text.index("테스트") < text.index("자료형")
    assert "추정" in row["problem"] and "confidential" not in str(row)


@pytest.mark.parametrize("other", [
    change("b", "a", day=9), change("b", "other"), change("b", "a", pr=None),
    change("b", "a") | {"sources": {"elsewhere.py"}},
])
def test_weak_or_unrelated_changes_are_not_linked(other):
    assert not list(sequences.extract("x", [change("a", "root"), other]))


def test_no_branch_guessing_or_test_only_stories():
    assert not list(sequences.extract("x", [change("a", "root"), change("b", "a"), change("c", "a")]))
    assert not list(sequences.extract("x", [change("a", "root", "pass", test=True),
                                             change("b", "a", "pass", test=True)]))


def test_shared_source_and_test_can_cross_pr_boundaries():
    row, = sequences.extract("x", [change("b", "a", pr="q", test=True), change("a", "root", test=True)])
    assert row["evidence_ids"] == ["a", "b"]


def test_codex_cli_round_trip(sequence, tmp_path):
    p, row, _ = sequence
    candidates.save(p, [row], p.revision)
    packet = json.loads(invoke(p.path, "experience", "codex").output)
    packet["candidates"][0]["title"] = "검사 조건의 변경 과정"
    file = tmp_path / "review.json"
    file.write_text(json.dumps(packet))
    result = invoke(p.path, "experience", "codex", "--apply", str(file))
    key, = json.loads(result.output)["candidate_ids"]
    assert candidates.details(p, key)["steps"] == row["steps"]
    file.write_text("{")
    assert invoke(p.path, "experience", "codex", "--apply", str(file)).exit_code == 1
