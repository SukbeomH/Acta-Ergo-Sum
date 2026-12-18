import json

import pytest

from acta.portfolio.gap_rules import extract
from acta.portfolio.privacy import findings


def edit(text, name="SecretStore.py", old=""):
    lines = ["-" + line for line in old.splitlines()] + ["+" + line for line in text.splitlines()]
    return dict(filename=name, patch="@@ -1 +1 @@\n" + "\n".join(lines))


@pytest.mark.parametrize("text,kind", [
    ("try:\n    os.replace(tmp, output)\nfinally:\n    if tmp.exists():\n        tmp.unlink()", "replace_cleanup"),
    ("if not math.isfinite(x) or x < 0:\n    raise ValueError()", "finite_guard"),
    ("if not path.exists() or path.is_symlink():\n    raise RuntimeError()", "symlink_guard"),
    ("finally:\n    if secret:\n        secret.close()", "finally_close"),
])
def test_added_pattern(text, kind):
    row, = extract([edit(text, "tests/sample.py"), edit(text), edit(text)])
    assert row["kind"] == kind and row["file_indices"] == [1, 2]
    assert not row["test_indices"] and not row["validation"]
    assert "추정" in row["problem"] and "secret" not in json.dumps(row).lower()
    assert not findings(dict(role="검토", **{k: row[k] for k in ("title", "problem", "solution", "skills")}), [])
    assert not extract([edit(text, old=text), edit(text, "test_example.py"), edit(text, "sample.js")])


@pytest.mark.parametrize("text", [
    "if math.isfinite(x):\n    raise TypeError()",
    "if not path.is_symlink():\n    raise ValueError()",
    "if not isfinite(x) and debug:\n    raise ValueError()",
    "if not isfinite(x):\n    return None\nraise ValueError()",
    "os.replace(tmp, out)\nother.unlink()",
    "finally:\n    pass\nf.close()",
    "# finally:\n#     f.close()",
    'doc = """\nfinally:\n    f.close()\n"""',
])
def test_not_supported(text):
    assert not extract([edit(text)])


def test_do_not_join_unrelated_lines():
    for separator in ("@@ -4 +5 @@", "     pass"):
        assert not extract([{"filename": "a.py", "patch": "@@ -1 +1 @@\n+finally:\n" + separator + "\n+    f.close()"}])
