import json

import pytest

from acta.portfolio.privacy import findings
from acta.portfolio.semantics import extract


def file(lines, name="internal.py"):
    return {"filename": name, "patch": "@@ -1,2 +1,3 @@\n" + lines}


@pytest.mark.parametrize("name,lines,kind", [
    ("a.py", "-key=cfg.key or fallback(),\n+key=cfg.key if cfg.key is not None else fallback(),", "explicit_default"),
    ("a.py", "-return value or default\n+return value if value is not None else default", "explicit_default"),
    ("a.ts", "-const a = b || c;\n+const a = b ?? c;", "explicit_default"),
    ("a.tsx", "-return item.value\n+return item?.value", "optional_access"),
    ("a.go", "+obj.mu.Lock()\n+defer obj.mu.Unlock()", "lock_scope"),
    ("a.go", "+ctx, release := context.WithTimeout(context.Background(), timer)\n+defer release()", "deadline"),
    ("a.go", "+if row == nil {\n+return 0\n+}", "missing_guard"),
    ("a.py", "+if row is None:\n+    return", "missing_guard"),
])
def test_logic_changes_are_local_and_safe(name, lines, kind):
    candidate, = extract([{}, file(lines, name)])
    assert candidate["kind"] == kind and candidate["file_indices"] == [1]
    assert not candidate["validation"] and not candidate["test_indices"]
    public = {k: candidate[k] for k in ("title", "problem", "solution", "skills", "validation")}
    assert not findings(dict(public, role="개발"), [])


def test_translation_with_fallback_and_targeted_tests():
    caller = file("+if (enabled\n+    and is_cross_language(query_lang, languages)\n+    and languages):\n+    q = await translate_query(raw, lang)")
    handler = file("+async def translate_query(\n+    query: str,\n+    lang: str,\n+):\n+    try:\n+        return await call(query)\n+    except Exception as err:\n+        log(err)\n+        return query")
    test = file("+def test_other():\n+    assert is_cross_language('en', {'ko'})", "tests/spec.py")
    irrelevant = file("+def test_misc():\n+    assert unrelated()", "test_demo.py")
    result, = extract([caller, handler, test, irrelevant])
    assert result["kind"] == "query_translation"
    assert result["file_indices"] == [0, 1] and result["test_indices"] == [2]
    assert "예외" in result["solution"] and "테스트" in result["validation"]
    assert "translate_query" not in json.dumps(result)
    assert "예외" not in extract([caller])[0]["solution"]


@pytest.mark.parametrize("f", [
    file("-foo=key or alt\n+foo=key if other is not None else alt"),
    file("-foo=key or alt\n+foo=key if key is not None else unrelated"),
    file("-foo=key or alt\n@@ -9 +9 @@\n+foo=key if key is not None else alt"),
    file("+if row is None:\n+    return", "tests/test_demo.py"),
    file("+obj.mu.Lock()\n+defer other.mu.Unlock()", "a.go"),
    file("+q = await translate_query(raw, lang)"),
    file("+// if (item == null) return", "a.js"),
    file("-return item.name\n+return other?.name", "a.js"),
    file("-return item.name\n+return item?.name", "a.md"),
    {"filename": "something.go", "patch": None},
])
def test_no_claim_from_incomplete_or_unrelated_change(f):
    assert extract([f]) == []


@pytest.mark.parametrize("lines,expected", [
    (" except Exception:\n+    pool.shutdown(wait=False, cancel_futures=True)\n     raise", "cancel_pending"),
    ("     item = json.loads(line)\n except json.JSONDecodeError:\n+    continue", "skip_malformed_json"),
    ("     item = json.loads(line)\n+except JSONDecodeError as e:\n+    log(e)\n+    continue", "skip_malformed_json"),
])
def test_exception_handler_with_unchanged_context(lines, expected):
    item, = extract([file(lines)])
    assert item["kind"] == expected


@pytest.mark.parametrize("lines", [
    " except Exception:\n+    log(err)\n     pool.shutdown(cancel_futures=True)\n     raise",
    " except Exception:\n+    pool.shutdown(cancel_futures=False)\n     raise",
    " except Exception:\n+    pool.shutdown(cancel_futures=True)\n return",
    "     item = json.loads(line)\n except json.JSONDecodeError:\n     continue\n+next_action()",
    "     item = json.loads(line)\n+except json.JSONDecodeError:\n+    return",
])
def test_absent_or_unchanged_failure_path(lines):
    assert extract([file(lines)]) == []
