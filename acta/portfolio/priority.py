"""Explain review order using the evidence shape of validated candidates."""

_LINKED_TEST_RULES = {
    "missing_guard",
    "cancel_pending", "skip_malformed_json", "explicit_default", "query_translation",
    "translation_fallback", "optional_access", "deadline", "lock_scope",
}
_SPECIFIC = (_LINKED_TEST_RULES - {"missing_guard"}) | {
    "replace_cleanup", "finite_guard", "symlink_guard", "finally_close",
}


def assess(row: dict, *, partial: bool = False) -> dict:
    """Score once per evidence type, independently of prose and change volume."""
    kind = row["kind"].removeprefix("codex_")
    reasons, cautions = [], []
    score = 0
    if kind in _SPECIFIC:
        score = 40
        reasons.append("구체적 처리 동작을 규칙으로 확인")
    elif kind == "sequence":
        score = 25
        reasons.append("연속 변경에서 처리 과정 추출")
    elif kind == "model" or row["kind"] == "codex_discovery":
        score = 25
        reasons.append("변경 근거를 인용한 해결 방법")
    else:
        cautions.append("해결 방법의 구체성 확인 필요")

    steps = row.get("steps", [])
    if len(steps) > 1:
        score += 20
        reasons.append("여러 커밋의 변경 순서 확인")
    # Candidate validation guarantees commit IDs followed by at most one PR.
    if len(row["evidence_ids"]) == max(1, len(steps)) + 1:
        score += 15
        reasons.append("연결된 변경 요청 확인")

    if row["test_indices"]:
        if kind in _LINKED_TEST_RULES:
            score += 25
            reasons.append("테스트 변경에서 관련 함수 호출과 검증문 확인")
        else:
            score += 5
            reasons.append("같은 변경 과정에 테스트 수정 포함")
            cautions.append("테스트와 해결 방법의 관련성 확인 필요")
        cautions.append("테스트 실행 결과 미확인")
    else:
        cautions.append("연결된 테스트 근거 없음")
    if partial:
        score -= 20
        cautions.append("변경분이 일부 누락됐을 가능성")
    return {"score": max(0, score), "reasons": reasons, "cautions": cautions}
