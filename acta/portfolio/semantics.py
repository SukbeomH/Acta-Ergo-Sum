"""Conservative, local diff analysis. Only fixed descriptions leave the matcher."""
from __future__ import annotations

import ast
from pathlib import PurePosixPath
import re


_TEXT = {
    "cancel_pending": (
        "작업 실패 시 대기 작업 취소", "처리 중 예외가 발생해도 대기 중인 작업이 실행될 수 있습니다.",
        "예외 처리 경로에서 대기 중인 작업을 취소하도록 실행 풀을 종료하고 예외를 다시 전달했습니다.",
        "동시성 제어, 예외 처리"),
    "skip_malformed_json": (
        "잘못된 입력을 건너뛰는 반복 처리", "데이터 형식이 잘못된 항목이 있으면 나머지 입력 처리도 중단될 수 있습니다.",
        "입력 해석 중 형식 오류가 발생하면 해당 항목을 건너뛰고 다음 항목을 처리하도록 변경했습니다.",
        "입력 검증, 예외 처리"),
    "explicit_default": (
        "빈 값과 미설정 상태 구분", "값의 참과 거짓을 기준으로 기본값을 선택하면 빈 값도 대체될 수 있습니다.",
        "값이 없는 경우에만 기본값을 적용하고 명시적으로 입력한 빈 값은 유지하도록 조건을 변경했습니다.",
        "경계 조건 분석, 기본값 처리"),
    "query_translation": (
        "언어 차이를 고려한 검색어 처리", "검색어와 문서의 언어가 다르면 같은 개념을 다른 단어로 표현할 수 있습니다.",
        "언어 차이를 확인한 뒤 필요한 경우에 검색어를 번역하도록 분기했습니다.",
        "검색, 다국어 처리"),
    "translation_fallback": (
        "검색어 번역 실패 처리", "번역 호출 실패가 검색 요청에 영향을 줄 수 있습니다.",
        "번역 예외가 발생하면 원래 검색어를 반환하도록 처리했습니다.",
        "다국어 처리, 예외 처리"),
    "optional_access": (
        "선택적 속성 접근", "대상이 없을 때 속성을 직접 읽으면 오류가 발생할 수 있습니다.",
        "대상이 없는 경우 속성 접근을 건너뛰도록 조건부 접근으로 변경했습니다.",
        "예외 예방, 경계 조건 분석"),
    "deadline": (
        "작업 대기 시간 제한", "작업이 지연될 때 대기 시간이 길어질 수 있습니다.",
        "시간 제한이 있는 실행 문맥을 만들고 함수가 끝날 때 취소하도록 처리했습니다.",
        "시간 제한, 자원 관리"),
    "lock_scope": (
        "동시 접근 제어", "여러 실행 흐름이 같은 자원에 접근할 때 동기화가 필요할 수 있습니다.",
        "잠금을 획득하고 함수가 종료될 때 같은 잠금을 해제하도록 처리했습니다.",
        "동시성 제어, 자원 관리"),
    "missing_guard": (
        "누락된 값에 대한 조기 반환", "값이 없을 때 이후 처리를 계속할지 구분해야 합니다.",
        "값이 없는 경우 먼저 반환하는 조건을 추가했습니다.",
        "입력 검증, 경계 조건 분석"),
}
_TEST_PATH = re.compile(r"(^|/)(__tests__|tests?|specs?)/|(^|/)test_|[._](test|spec)\.", re.I)
_ASSERT = re.compile(r"\b(?:assert\w*|expect|require|t\.(?:Errorf?|Fatalf?))\b")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@.*$", re.M)
_FUNC = re.compile(r"\b(?:def|function|func)\s+(?:\([^)]*\)\s*)?(\w+)\s*\(")


def _hunks(files):
    for index, file in enumerate(files):
        if not isinstance(file, dict):
            continue
        name, patch = file.get("filename"), file.get("patch")
        if not isinstance(name, str) or not isinstance(patch, str) or len(patch) > 512_000:
            continue
        suffix = PurePosixPath(name).suffix
        if suffix not in {".py", ".ts", ".tsx", ".js", ".jsx", ".go"}:
            continue
        for hunk in _HUNK.split(patch)[1:]:
            old, new, after = [], [], []
            for line in hunk.splitlines():
                text = line[1:].strip()
                if not text or text.startswith(("#", "//", "/*", "*", '"""', "'''")):
                    continue
                if line[0] in " +":
                    after.append((line[0] == "+", line[1:]))
                if line[0] in "+-":
                    (new if line[0] == "+" else old).append(text)
            if new:
                yield index, suffix, bool(_TEST_PATH.search(name)), old, new, after


def _explicit_default(old: list[str], new: list[str]) -> bool:
    # Match a complete expression, including its assignment target and unchanged fallback.
    replacements = set()
    for line in new:
        if " is not None else " not in line or len(line) > 4096 or ";" in line:
            continue
        try:
            node = ast.parse(line.rstrip(",")).body[0]
        except (SyntaxError, RecursionError, ValueError):
            continue
        if not isinstance(node, (ast.Assign, ast.Return, ast.Expr)) or not isinstance(node.value, ast.IfExp):
            continue
        expr = node.value
        test = expr.test
        if (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.IsNot)
                and isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value is None
                and isinstance(expr.body, (ast.Name, ast.Attribute))
                and ast.dump(expr.body) == ast.dump(test.left)):
            node.value = ast.BoolOp(op=ast.Or(), values=[expr.body, expr.orelse])
            replacements.add(ast.dump(node))
    for line in old:
        if not replacements or " or " not in line or len(line) > 4096 or ";" in line:
            continue
        try:
            if ast.dump(ast.parse(line.rstrip(",")).body[0]) in replacements:
                return True
        except (SyntaxError, RecursionError, ValueError):
            continue
    return False


def _exception_changes(after):
    # Only attribute new handler logic. Existing try/except headers often appear as context.
    for pos, (added, line) in enumerate(after):
        if not re.match(r"except(?:\s|:)", line.strip()):
            continue
        indent = len(line) - len(line.lstrip())
        handler = []
        for changed, next_line in after[pos + 1:pos + 24]:
            if len(next_line) - len(next_line.lstrip()) <= indent:
                break
            handler.append(next_line.strip())
            if changed and re.search(r"\.shutdown\(|\bcancel_futures\b|^(?:continue|raise)\b", handler[-1]):
                added = True
        if not added:
            continue
        body = "\n".join(handler)
        if (re.search(r"\.shutdown\([^)]{0,256}\bcancel_futures\s*=\s*True\b[^)]*\)", body)
                and re.search(r"(?m)^raise(?:\s|$)", body.split("cancel_futures", 1)[-1])):
            yield "cancel_pending"
        if ("JSONDecodeError" in line and "continue" in handler
                and any(re.search(r"\bjson\.loads\(", prev) for _, prev in after[max(0, pos - 8):pos])):
            yield "skip_malformed_json"


def _rules(suffix: str, old: list[str], new: list[str]):
    code = "\n".join(new)
    if suffix == ".py":
        if _explicit_default(old, new):
            yield "explicit_default"
        if re.search(r"(?m)^if [\w.]+ is None:\s+return\b", code):
            yield "missing_guard"
    elif suffix == ".go":
        if re.search(r"(?m)^\w+,\s*(\w+)\s*:?=\s*context\.WithTimeout\([^\n]+\)\s+defer \1\(\)", code):
            yield "deadline"
        if re.search(r"(?m)^([\w.]+)\.Lock\(\)\s+defer \1\.Unlock\(\)", code):
            yield "lock_scope"
        if re.search(r"(?m)^if [\w.]+ == nil\s*\{\s*return\b", code):
            yield "missing_guard"
    else:
        removed = set(old)
        for line in new:
            if not re.match(r"^(?:return |(?:let |const |var )?[\w.]+\s*=\s*)[\w.]+\s*\?", line):
                continue
            if "??" in line and line.replace("??", "||") in removed and re.search(r"[\w.]+\s*\?\?", line):
                yield "explicit_default"
            if "?." in line and line.replace("?.", ".") in removed and re.search(r"[\w.]+\?\.\w+", line):
                yield "optional_access"
        if re.search(r"(?m)^if\s*\([\w.]+\s*==\s*null\)\s*\{?\s*return\b", code):
            yield "missing_guard"


def extract(files: list[dict]) -> list[dict]:
    """Return local source and test indices alongside reviewable Korean suggestions."""
    sources, symbols, tests = {}, {}, {}
    translations, fallbacks = {}, {}
    for index, suffix, is_test, old, new, after in _hunks(files):
        code = "\n".join(new)
        if is_test:
            if _ASSERT.search(code):
                tests.setdefault(index, set()).update(re.findall(r"\b(\w+)\s*\(", code))
            continue
        changes = list(_rules(suffix, old, new))
        if suffix == ".py":
            changes.extend(_exception_changes(after))
        functions = _FUNC.findall(code) if changes else []
        for kind in dict.fromkeys(changes):
            sources.setdefault(kind, set()).add(index)
            symbols.setdefault(kind, set()).update(functions if len(functions) == 1 else [])
        if suffix != ".py":
            continue
        for pos, line in enumerate(new):
            if not line.startswith(("if ", "if(")):
                continue
            condition, colon, body = "\n".join(new[pos:pos + 12]).partition(":")
            if not colon or not re.search(r"cross_lang\w*|lang\w* (?:!=|not in) ", condition):
                continue
            for statement in body.splitlines():
                if re.match(r"(?:(?:async )?def |else:|elif |return |if )", statement):
                    break
                call = re.match(r"\w+\s*=\s*(?:await )?(translate\w*query\w*)\(", statement)
                if call:
                    translations.setdefault(call[1], set()).add(index)
                    symbols.setdefault("query_translation", set()).update(
                        re.findall(r"\b(\w*cross_lang\w*)\(", condition))
                    break
        for part in re.split(r"(?m)^(?:async )?def ", code)[1:]:
            func = re.match(r"(translate\w*query\w*)\(\s*(query|text)\b", part)
            if func and re.search(r"(?m)^except\b[^\n]*:\n(?:[^\n]*\n){0,4}return " + func[2] + r"$", part):
                fallbacks[func[1]] = index

    joined = translations.keys() & fallbacks.keys()
    for name, indices in translations.items():
        sources.setdefault("query_translation", set()).update(indices)
        symbols["query_translation"].add(name)
        if name in joined:
            sources["query_translation"].add(fallbacks[name])
    for name in sorted(fallbacks.keys() - joined):
        sources.setdefault("translation_fallback", set()).add(fallbacks[name])
        symbols.setdefault("translation_fallback", set()).add(name)

    candidates = []
    for kind, indices in sources.items():
        title, problem, solution, skills = _TEXT[kind]
        if kind == "query_translation" and joined:
            solution += " 번역 예외가 발생하면 원래 검색어를 반환하도록 처리했습니다."
            skills += ", 예외 처리"
        related = sorted(i for i, calls in tests.items() if calls & symbols[kind])
        candidates.append(dict(kind=kind, title=title, problem=problem, solution=solution, skills=skills,
                               validation="관련 함수 호출과 검증문이 포함된 테스트 변경을 확인했습니다." if related else "",
                               file_indices=sorted(indices), test_indices=related))
    return candidates
