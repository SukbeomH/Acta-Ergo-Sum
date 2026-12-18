from acta.portfolio.similarity import cluster


def row(commit, **kwargs):
    return dict(project_id="p", evidence_ids=[commit, "pr"], kind="model", origin="local_model",
                title="입력 검사", skills="입력 검증",
                problem="값이 없을 때 이후 처리를 계속할지 구분해야 합니다.",
                solution="값이 없는 경우 먼저 반환하는 조건을 추가했습니다.") | kwargs


def test_variants_and_templates_across_projects():
    rows = {"c": row("b", project_id="other"),
            "b": row("a", origin="codex", kind="codex_model", problem="값 누락", solution="조기 반환"),
            "a": row("a"), "d": row("c", solution="값이 없는경우 먼저 반환하는 조건을 추가했습니다!")}
    assert cluster(rows) == [["a", "b", "c", "d"]]
    assert cluster({}) == []


def test_shared_metadata_does_not_conflate_different_work():
    rows = {"a": row("a"), "b": row("a", solution="값이 없는 경우 먼저 반환하는 조건을 제거했습니다."),
            "c": row("b", problem="여러 작업의 실행 순서가 뒤섞입니다."),
            "d": row("c", solution="값이 없는 경우 먼저 반환하지 않는 조건을 추가했습니다.")}
    assert cluster(rows) == [["a"], ["b"], ["c"], ["d"]]


def test_sequence_must_match_all_ordered_commits_to_fold_an_edit():
    def sequence(*ids):
        return dict(steps=[dict(evidence_id=i) for i in ids], evidence_ids=list(ids))
    rows = {"a": row("a", origin="sequence", kind="sequence", **sequence("a", "b")),
            "b": row("a", origin="codex", kind="codex_sequence", solution="검토본", **sequence("a", "b")),
            "c": row("a", origin="codex", kind="codex_sequence", solution="다른 작업", **sequence("a", "c"))}
    assert cluster(rows) == [["a", "b"], ["c"]]


def test_no_chaining_even_with_reordered_input():
    a = "작업 도중 임시 파일이 남아 후속 작업 처리에 영향을 줄 수 있습니다."
    b = a.replace("도중", "중간")
    c = b.replace("후속", "다음")
    rows = {k: row(k, problem=t) for k, t in zip("abc", (a, b, c))}
    assert cluster({"a": rows["a"], "b": rows["b"]}) == [["a", "b"]]
    assert cluster({"b": rows["b"], "c": rows["c"]}) == [["b", "c"]]
    assert len(cluster(rows)) == 2
    assert cluster(dict(reversed(rows.items()))) == cluster(rows)
