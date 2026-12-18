"""Narrow Python rules for previously uncovered changes. Never copy patch text."""
from __future__ import annotations

import ast
from collections import defaultdict
import re

from .semantics import _HUNK, _TEST_PATH

_TEXT = {
    "replace_cleanup": (
        "파일 교체와 잔여 파일 정리",
        "저장 도중 남을 수 있는 파일을 정리하려는 의도로 추정됩니다.",
        "파일 교체 과정에서 원본 경로에 남은 파일을 정리하도록 처리했습니다.",
        "파일 처리, 자원 관리"),
    "finite_guard": (
        "유한한 숫자만 허용하는 검사",
        "계산에 부적합한 수치가 후속 처리로 넘어가는 것을 막으려는 의도로 추정됩니다.",
        "숫자가 유한하지 않으면 예외를 발생시키는 조건을 추가했습니다.",
        "입력 검증, 경계 조건 분석"),
    "symlink_guard": (
        "심볼릭 링크 경로 검사",
        "링크를 통해 의도하지 않은 경로를 처리하는 것을 막으려는 의도로 추정됩니다.",
        "경로가 심볼릭 링크인 경우 예외를 발생시키는 조건을 추가했습니다.",
        "경로 검증, 파일 처리"),
    "finally_close": (
        "종료 시 자원 반환",
        "예외가 발생해도 자원 정리를 건너뛰지 않으려는 의도로 추정됩니다.",
        "종료 처리 구문에서 자원을 닫도록 변경했습니다.",
        "자원 관리, 예외 처리"),
}


def _guard(line):
    try:
        test = ast.parse(line + " pass").body[0].test
    except (SyntaxError, AttributeError, RecursionError, ValueError):
        return
    terms = test.values if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) else [test]
    for term in terms:
        if isinstance(term, ast.UnaryOp) and isinstance(term.op, ast.Not):
            call = term.operand
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            if ((isinstance(func, ast.Name) and func.id == "isfinite")
                    or (isinstance(func, ast.Attribute) and func.attr == "isfinite"
                        and isinstance(func.value, ast.Name) and func.value.id == "math")):
                yield "finite_guard"
        if isinstance(term, ast.Call) and isinstance(term.func, ast.Attribute) and term.func.attr == "is_symlink":
            yield "symlink_guard"


def _patterns(lines):
    # Source fragments need not form a complete AST. Keep indentation and never
    # join a guard to a statement in a different block or across context lines.
    for i, raw in enumerate(lines):
        line = raw.lstrip()
        depth = len(raw) - len(line)
        if line.startswith("if ") and line.endswith(":") and i + 1 < len(lines):
            body = lines[i + 1]
            if len(body) - len(body.lstrip()) > depth and re.match(r"raise\s+", body.lstrip()):
                yield from _guard(line)
        replace = re.match(r"os\.replace\(\s*([\w.]+)\s*,", line)
        if replace or line == "finally:":
            for following in lines[i + 1:i + 12]:
                text = following.lstrip()
                if not text or text.startswith(("def ", "class ", "async def ")):
                    break
                indent = len(following) - len(text)
                if replace:
                    if indent < depth and not text.startswith(("except", "finally:")):
                        break
                    if re.match(rf"(?:{re.escape(replace[1])}\.unlink\(|os\.unlink\({re.escape(replace[1])}\))", text):
                        yield "replace_cleanup"
                        break
                elif indent <= depth:
                    break
                elif re.fullmatch(r"[\w.]+\.close\(\)", text):
                    yield "finally_close"
                    break


def extract(files: list[dict]) -> list[dict]:
    matches = defaultdict(set)
    for index, file in enumerate(files):
        if not isinstance(file, dict):
            continue
        name, patch = file.get("filename"), file.get("patch")
        if (not isinstance(name, str) or not name.endswith(".py") or _TEST_PATH.search(name)
                or not isinstance(patch, str) or len(patch) > 512_000):
            continue
        for hunk in _HUNK.split(patch)[1:]:
            old, new = [], []
            quote = None
            for raw in hunk.splitlines():
                if not raw or raw[0] not in "+- ":
                    continue
                code = raw[1:].split("#", 1)[0].rstrip()
                marks = re.findall(r"\"\"\"|'''", code)
                if quote or marks:
                    for mark in marks:
                        if quote == mark:
                            quote = None
                        elif not quote:
                            quote = mark
                    code = ""
                if not code and not marks and not quote and raw[0] != " ":
                    continue
                if raw[0] != "-":
                    new.append(code if raw[0] == "+" else "")
                if raw[0] != "+":
                    old.append(code if raw[0] == "-" else "")
            for kind in set(_patterns(new)) - set(_patterns(old)):
                matches[kind].add(index)
    return [dict(kind=k, title=_TEXT[k][0], problem=_TEXT[k][1], solution=_TEXT[k][2],
                 skills=_TEXT[k][3], validation="", file_indices=sorted(matches[k]), test_indices=[])
            for k in _TEXT if k in matches]
