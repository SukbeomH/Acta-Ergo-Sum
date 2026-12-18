"""Project changed hunks into ordered, fixed-vocabulary review cues."""
from pathlib import PurePosixPath
import re

from .intent import _CHECK, _SOURCE, _TEST
from .semantics import _HUNK

_OPERATIONS = (
    (r"\b(?:mkdtemp|TemporaryDirectory)\s*\(", "임시 디렉터리 생성"),
    (r"\b(?:mkstemp|NamedTemporaryFile)\s*\(", "임시 파일 생성"),
    (r"\b(?:mkdir|makedirs)\s*\(", "디렉터리 생성"),
    (r"\b(?:shutil\.)?rmtree\s*\(", "디렉터리 트리 삭제 시도"),
    (r"\b(?:os\.remove|unlink)\s*\(", "파일 삭제 시도"),
    (r"\bos\.replace\s*\(", "파일 교체"),
    (r"\.flush\s*\(", "버퍼 비우기"),
    (r"\bos\.fsync\s*\(", "디스크 동기화"),
    (r"\.is_symlink\s*\(", "심볼릭 링크 검사"),
    (r"\.(?:is_dir|is_file|exists)\s*\(", "경로 상태 검사"),
    (r"\.(?:resolve|relative_to|is_relative_to)\s*\(", "경로 계산"),
    (r"\bexcept\s+OSError\b", "운영체제 오류 처리"),
    (r"\bexcept\s+(?:ValueError|TypeError)\b", "값 또는 자료형 오류 처리"),
    (r"\bfinally\b", "종료 처리"),
    (r"\.close\s*\(", "자원 닫기"),
    (r"\.rollback\s*\(", "롤백 시도"),
    (r"\.wait\s*\(", "작업 대기"),
    (r"\btimeout\s*=(?!=)", "시간 제한 지정"),
    (r"\bif\s+not\s+(\w+)\s+or\s+\1\s+in\b", "빈 값 또는 기존 항목 검사"),
    (r"\bis\s+(?:not\s+)?None\b|(?:===?|!==?)\s*null\b", "누락 여부 검사"),
    (r"\b(?:isfinite|isFinite)\s*\(", "유한성 검사"),
    (r"\b(?:isnan|isNaN)\s*\(", "숫자가 아닌 값 검사"),
    (r"\bisinstance\s*\(", "자료형 검사"),
    (r"\b(?:float|int)\s*\(", "숫자 변환"),
    (r"\bjson\.loads?\s*\(", "구조화된 입력 해석"),
    (r"\b(?:raise|throw)\b", "예외 발생"),
    (r"\breturn\s+(?:None|null)\b", "값 없음 반환"),
    (r"\bcontinue\b", "다음 항목 진행"),
)
_PATTERNS = [(re.compile(pattern), label) for pattern, label in _OPERATIONS]
_LITERAL = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#.*|//.*''')


def _lines(hunk, sign):
    block = None
    for line in hunk.splitlines():
        if not line.startswith((sign, " ")):
            continue
        text = line[1:].strip()
        if block:
            if block in text:
                block = None
            continue
        if text.startswith(('"""', "'''", "/*")):
            end = "*/" if text.startswith("/*") else text[:3]
            if end not in text[len(end):]:
                block = end
            continue
        if line.startswith(sign) and text and not text.startswith(("--", "*")):
            yield _LITERAL.sub(" ", text).strip()


def _operations(lines):
    labels = []
    for text in lines:
        matches = [(m.start(), label) for pattern, label in _PATTERNS if (m := pattern.search(text))]
        for _, label in sorted(matches):
            if not labels or labels[-1] != label:
                labels.append(label)
    return labels


def inspect_changes(files: list[dict]) -> dict:
    """Only source edits produce signals. Test indices mean co-occurrence, not execution."""
    sources, tests, signals = [], [], []
    for index, file in enumerate(files):
        if not isinstance(file, dict):
            continue
        name, patch = file.get("filename"), file.get("patch")
        if not isinstance(name, str) or PurePosixPath(name).suffix.lower() not in _SOURCE:
            continue
        if not isinstance(patch, str) or len(patch) > 512_000:
            continue
        for hunk in _HUNK.split(patch)[1:]:
            added = list(filter(None, _lines(hunk, "+")))
            if not added:
                continue
            if _TEST.search(name):
                if any(_CHECK.search(line) for line in added):
                    tests.append(index)
                    break
                continue
            if not sources or sources[-1] != index:
                sources.append(index)
            after = _operations(added)
            before = _operations(_lines(hunk, "-"))
            if after and before != after:
                signals.append(dict(index=index, before=before, after=after))
    return dict(file_indices=sources, test_indices=tests, signals=signals)
