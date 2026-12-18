import pytest

from acta.portfolio.privacy import FIELDS, findings, generalize, render


def example():
    return {"title": "중복 요청 제어", "problem": "재시도 중 중복 저장",
            "role": "API 개발", "solution": "멱등성 키를 사용해 이전 결과를 반환했습니다."}


@pytest.mark.parametrize("risk", [
    "AcmeVault에서 구현", "ＡＣＭＥ－ＶＡＵＬＴ", "a c m e vault", "acme\u200bvault",
    "secret@example.test", "@colleague", "https://secret.example.com", "secret.internal",
    "PR #45", "BILLING-473", "9af17e2", "/internal/refund", r"C:\private\pay",
    "OrderSettlementBatchService", "customer_payment_history", "myHandler()",
    "OrderService", "customerId", "secret。internal", "사내.한국",
    "50% 더 빠르게", "１００ｍｓ", "2025년 배포", "1.2.3.4",
    "정상\n\n    secret", "숨김\u202esecret", "숨김\u2028secret", "&#64;name",
    "![a](link)", "[ref]: value", "<!--secret-->", "<details>", "`secret`",
])
def test_identifiers_and_unsafe_text_block_publication_without_echo(risk):
    content = example() | {"validation": risk}
    reasons = findings(content, ["AcmeVault"])
    assert reasons and risk not in str(reasons)


def test_seed_withholds_unsafe_fields_and_never_reads_statement_or_metadata():
    claim = {"statement": "secret statement", "evidence_ids": ["e_secret"],
             "role": "API 개발", "problem": "AcmeVault 재시도 장애", "action": "요청 키 검사",
             "result": "90% 개선"}
    draft = generalize(claim, ["acmevault"])
    assert tuple(draft) == FIELDS
    assert draft["solution"] == "요청 키 검사"
    assert "AcmeVault" not in str(draft) and "secret" not in str(draft) and "90" not in str(draft)
    assert findings(draft, ["acmevault"])
    assert generalize({"statement": "secret"}, [])["solution"] == ""


def test_short_project_name_with_separator_cannot_be_published():
    assert findings(example() | {"title": "Ａ－Ｂ에서 작업"}, ["AB"])
    assert not findings(example() | {"title": "Stable connection"}, ["AB"])


def test_plain_text_export_contains_no_metadata_or_optional_empty_sections():
    content = example()
    assert not findings(content, ["my-private-org", "kim"])
    assert render(content) == (
        "# 중복 요청 제어\n\n## 문제\n\n재시도 중 중복 저장\n\n## 본인 역할\n\nAPI 개발"
        "\n\n## 해결 방법\n\n멱등성 키를 사용해 이전 결과를 반환했습니다.\n"
    )


@pytest.mark.parametrize("bad", [{"title": ""}, {"cause": []}, {"source_id": "secret"}, {"skills": "<!--hidden-->"}])
def test_render_fails_closed_on_invalid_content(bad):
    with pytest.raises(ValueError):
        render(example() | bad)
