import pytest

from acta.portfolio.intent import describe
from acta.portfolio.privacy import findings


def edit(code, name="SecretName.py"):
    return {"filename": name, "patch": "@@ -1 +1 @@\n-old()\n+" + code}


@pytest.mark.parametrize("subject,code,word", [
    ("캐시 도입", "cache.get(k)", "캐시"),
    ("feat: backoff", "for attempt in attempts:", "재시도"),
    ("검증 강화", "if not value:", "검사"),
    ("모듈 분리", "def call():", "구조"),
    ("fallback", "except ValueError:", "대체"),
    ("perf: parallel", "await gather(tasks)", "작업"),
    ("fix: regression", "return False", "흐름"),
    ("시간 제한", "client(timeout=3)", "시간"),
    ("deduplicate", "seen = set()", "중복"),
])
def test_inferred_step(subject, code, word):
    result = describe(subject + " SecretName", [edit("unrelated()"), edit(code)])
    assert result["file_indices"] == [1] and result["test_indices"] == []
    assert word in result["action"] and "추정" in result["intent"]
    assert not findings(dict(title="변경", problem=result["intent"], role="개발",
                             solution=result["action"], skills=result["skills"]), ["SecretName"])


def test_pr_support_and_message_priority():
    files = [edit("cache.get(k)"), edit("retry()"), edit("assert ok", "tests/check.py")]
    pr = {"title": "캐시 도입"}
    assert describe("작업", files, pr)["file_indices"] == [0]
    result = describe("재시도", files, pr)
    assert result["file_indices"] == [1] and result["test_indices"] == [2]


def test_test_only_does_not_claim_execution():
    step = describe("fix", [edit("expect(actual)", "private.test.ts")])
    assert step["file_indices"] == [] and step["test_indices"] == [0]
    assert "통과" not in step["action"]


def test_unsubstantiated_text_is_ignored():
    assert describe("cache", [edit("# cache"), edit("cache.put()", "notes.md"),
                              edit("compute()"), {"filename": "a.py", "patch": "-cache()"}]) is None
    assert describe("change", [edit("cache.put()")]) is None


@pytest.mark.parametrize("message", ["revert: retry", "disable cache", "캐시 제거"])
def test_do_not_attribute_reversed_goal(message):
    assert describe(message, [edit("cache.retry()")], {"title": "add cache"}) is None
