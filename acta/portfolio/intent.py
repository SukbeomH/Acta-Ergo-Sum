"""Infer goals conservatively from commit descriptions and corroborating edits."""
from __future__ import annotations

from pathlib import PurePosixPath
import re

_SOURCE = {".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".kt",
           ".cs", ".c", ".cpp", ".swift", ".rb", ".php", ".mjs", ".vue", ".sql"}
_TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?)/|(?:^|/)test_|[._](?:test|spec)\.|Tests?\.", re.I)
_CHECK = re.compile(r"\b(?:assert\w*|expect|require|should\w*|t\.(?:Errorf?|Fatalf?))\b")
# Message cue, supporting code, action, inferred objective, skills.
_RULES = (
    (r"cache|memoiz|캐시", r"cache|memoiz|lru_cache",
     "캐시 처리 로직을 변경했습니다.", "반복 작업의 비용을 줄이려는", "캐시 설계, 성능 개선"),
    (r"retr(?:y|ies)|backoff|재시도", r"retry|retries|backoff|attempt",
     "재시도 처리를 변경했습니다.", "일시적인 실패에서 복구하려는", "장애 대응, 재시도 설계"),
    (r"fallback|폴백|대체 경로", r"fallback|except\b|catch\b|\?\?|\bor\b",
     "대체 경로를 조정했습니다.", "기본 경로를 쓸 수 없을 때도 처리를 이어가려는", "예외 처리"),
    (r"validat|guard|유효성|검증|누락", r"validat|guard|\b(?:if|raise|throw|check)\b",
     "검사 로직을 변경했습니다.", "예상 범위를 벗어난 값의 처리를 제어하려는", "입력 검증"),
    (r"timeout|시간 제한|타임아웃", r"timeout|deadline",
     "시간 제한 처리를 변경했습니다.", "작업 대기 시간을 제한하려는", "시간 제한, 자원 관리"),
    (r"dedup|중복 제거", r"distinct|unique|dedup|set\(|seen",
     "중복 처리 방식을 변경했습니다.", "같은 항목을 반복해서 처리하지 않으려는", "중복 제거"),
    (r"refactor|extract|decoupl|separat|리팩터링|리팩토링|분리|모듈화",
     r"\b(?:def|func|class|function|interface|struct|fn|import|export)\s|\bfrom\s|=>",
     "코드 구조를 조정했습니다.", "변경할 책임의 범위를 좁히려는", "구조 개선"),
    (r"\bperf\b|optimi[sz]|성능|최적화", r"batch|bulk|index|parallel|async|gather|pool|join|select\b",
     "작업 처리 방식을 조정했습니다.", "처리 비용을 줄이려는", "성능 개선"),
    (r"\bfix(?:es|ed)?\b|버그|오류 수정|오동작", r"\b(?:if|else|except|catch|throw|raise|return|guard)\b|\?\?",
     "처리 흐름을 수정했습니다.", "잘못된 동작을 바로잡으려는", "오류 분석"),
)


def _specific(action, code):
    if action == "검사 로직을 변경했습니다.":
        if "isinstance(" in code and "raise " in code:
            return "자료형 검사와 예외 발생 조건을 수정했습니다."
        if "isinstance(" in code:
            return "값의 자료형을 확인하는 검사를 변경했습니다."
        if "json.loads(" in code and "raise " in code:
            return "구조화된 입력을 해석하고 오류를 알리는 처리를 수정했습니다."
        if "len(" in code:
            return "길이나 개수를 확인하는 조건을 수정했습니다."
        if "except " in code:
            return "검사 조건과 예외 처리를 조정했습니다."
        if "!=" in code or "==" in code:
            return "값을 비교하는 검사 조건을 조정했습니다."
    if action == "시간 제한 처리를 변경했습니다." and "timeout=" in code:
        return "작업 호출에 대기 시간 제한을 지정했습니다."
    return action


def describe(message: str, files: list[dict], pr: dict | None = None) -> dict | None:
    """Project one step into fixed vocabulary. A PR cannot supply code evidence."""
    sources, tests = {}, []
    for i, file in enumerate(files):
        if not isinstance(file, dict):
            continue
        name, patch = file.get("filename"), file.get("patch")
        if not isinstance(name, str) or PurePosixPath(name).suffix.lower() not in _SOURCE:
            continue
        if not isinstance(patch, str) or len(patch) > 512_000:
            continue
        added = "\n".join(line[1:].strip() for line in patch.splitlines()
                          if line.startswith("+") and not line.startswith("+++ ")
                          and not line[1:].lstrip().startswith(("#", "//", "/*", "*", "--", '"""')))
        if not added.strip():
            continue
        if _TEST.search(name):
            if _CHECK.search(added):
                tests.append(i)
        else:
            sources[i] = added

    for text in (message, (pr or {}).get("title")):
        if not isinstance(text, str) or not text:
            continue
        if re.search(r"(?i)\b(?:revert|remove|disable|drop|without)\b|되돌리기|롤백|비활성화|제거|삭제",
                     text.replace("중복 제거", "")):
            break
        for cue, code, action, goal, skills in _RULES:
            if not re.search(cue, text, re.I):
                continue
            indices = [i for i, lines in sources.items() if re.search(code, lines, re.I)]
            if indices:
                action = _specific(action, "\n".join(sources[i] for i in indices))
                return dict(action=action, intent=goal + " 의도로 추정됩니다.", skills=skills,
                            file_indices=indices, test_indices=tests)
    if tests:
        return dict(action="테스트의 검증 코드를 변경했습니다.",
                    intent="기대 동작을 확인하려는 의도로 추정됩니다.", skills="테스트 설계",
                    file_indices=[], test_indices=tests)
    return None
