import json
from pathlib import Path
import subprocess

import pytest

from acta.portfolio.experience_analysis import analyze

DIFF = """diff --git a/secret b/secret
--- a/secret
+++ b/secret
@@ -1,1 +1,3 @@
-rollback()
+cache.get("internal_key")
+assert privateTest()
+# lock
"""


def test_diff_suggestions_do_not_quote_private_material_or_claim_success(tmp_path):
    path = tmp_path / "secret.patch"
    path.write_text(DIFF)
    proposal = analyze({}, path, None)
    assert "캐시" in proposal["solution"] and "테스트" in proposal["validation"]
    assert set(proposal) == {"solution", "validation"}
    for withheld in ("secret", "internal_key", "privateTest", "트랜잭션", "동시 접근", "통과"):
        assert withheld not in str(proposal)
    assert analyze({}, None, None) == {}


@pytest.mark.parametrize("raw", [b"+secret", b"abc\x00", b"\xff", b"X" * 65537])
def test_invalid_diff_does_not_start_model(raw, tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected subprocess"))
    patch = tmp_path / "selected.patch"
    patch.write_bytes(raw)
    with pytest.raises(ValueError):
        analyze({}, patch, tmp_path / "model.gguf")


def test_model_receives_only_explicit_fields_and_additions(tmp_path, monkeypatch):
    model = tmp_path / "local.gguf"
    model.touch()
    patch = tmp_path / "input.patch"
    patch.write_text(DIFF)
    monkeypatch.setenv("PRIVATE_TOKEN", "NO_ECHO")

    inputs = []

    def run(args, **kwargs):
        assert "--offline" in args and "NO_ECHO" not in str(kwargs["env"])
        assert "internal_key" not in str(args)
        prompt = Path(args[args.index("-f") + 1])
        inputs.append(prompt)
        data = json.loads(prompt.read_text(encoding="utf-8").splitlines()[-1])
        assert data == {"claim": {"role": "API 담당"},
                        "additions": ['cache.get("internal_key")', "assert privateTest()"]}
        kwargs["stdout"].write('{"solution":"캐시 조회"}\n[end of text]\n'.encode())

    monkeypatch.setattr(subprocess, "run", run)
    claim = {"role": "API 담당", "statement": "NO_ECHO", "evidence_ids": ["NO_ECHO"]}
    assert analyze(claim, patch, model) == {"solution": "캐시 조회"}
    assert not inputs[0].exists()


@pytest.mark.parametrize("response", [b"NO_ECHO", b'{"repo":"NO_ECHO"}', b'{"role":[]}',
                                     b'{"solution":"https://NO_ECHO"}', None])
def test_model_errors_never_echo_private_material(tmp_path, monkeypatch, response):
    model = tmp_path / "model.gguf"
    model.touch()

    def run(*args, **kwargs):
        if response is None:
            raise subprocess.CalledProcessError(1, "NO_ECHO")
        kwargs["stdout"].write(response)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(ValueError) as exc:
        analyze({}, None, model)
    assert "NO_ECHO" not in str(exc.value)


_CHANGES = [
    {"filename": "secret/README.md", "patch": DIFF},
    {"filename": "internal/private.py", "patch": "@@ -1 +1 @@\n-old_call()\n+new_call()"},
    {"filename": "tests/test_private.py", "patch": "@@ -0,0 +1 @@\n+assert result == expected"},
]
_RESPONSE = {
    "title": "실패 시 대체 처리", "problem": "조회 오류", "solution": "원래 요청을 유지합니다.",
    "skills": "예외 처리", "citations": [
        {"index": 1, "before": "old_call()", "after": "new_call()"},
        {"index": 2, "before": "", "after": "assert result == expected"},
    ],
}


def test_local_candidate_subprocess_with_citations(tmp_path, monkeypatch):
    import sys
    from acta.portfolio.experience_analysis import infer_candidate

    model = tmp_path / "local.gguf"
    model.write_bytes(b"GGUF")
    command = tmp_path / "llama-cli"
    command.write_text(f"""#!{sys.executable}
import json, sys, os
from pathlib import Path
assert "--offline" in sys.argv and os.environ["HF_HUB_OFFLINE"] == "1"
assert not os.environ.get("PRIVATE_TOKEN")
text = Path(sys.argv[sys.argv.index("-f")+1]).read_text()
assert "internal/private.py" not in text and "ignored" not in text
data = json.loads(text.splitlines()[-1])
assert data["changes"]["1"]["before"] == ["old_call()"]
assert data["changes"]["2"]["test"]
assert data["pr"] == {{"title":"change", "body":"scenario"}}
assert data["message"] == "reason"
print(json.dumps({_RESPONSE!r}))
""")
    command.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("PRIVATE_TOKEN", "NO_ECHO")
    candidate = infer_candidate(_CHANGES, "reason", {"title":"change", "body":"scenario", "url":"ignored"}, model)
    assert candidate["file_indices"] == [1] and candidate["test_indices"] == [2]
    assert "테스트" in candidate["validation"] and "통과" not in candidate["validation"]
    for private in ("citations", "old_call", "new_call", "private.py", "scenario"):
        assert private not in str(candidate)


@pytest.mark.parametrize("invalid", [
    {"index": True}, {"index": 0}, {"index": 99}, {"before": ""}, {"after": "old_call()"},
    {"after": "new_call"}, {"before": "other_call()"}, {"after": "assert result == expected"},
])
def test_local_candidate_rejects_unverifiable_quotes(monkeypatch, invalid):
    from acta.portfolio import experience_analysis as analysis
    response = _RESPONSE | {"citations": [_RESPONSE["citations"][0] | invalid]}
    monkeypatch.setattr(analysis, "_infer", lambda *args: response)
    assert analysis.infer_candidate(_CHANGES, "", None, Path("")) is None


def test_local_candidate_needs_code_changes_and_no_private_fields(monkeypatch):
    from acta.portfolio import experience_analysis as analysis
    monkeypatch.setattr(analysis, "_infer", lambda *args: pytest.fail("test-only input"))
    assert analysis.infer_candidate(_CHANGES[2:], "", None, Path("")) is None
    for item in (None, {"source": "private"}, _RESPONSE | {"title": "private/path"},
                 _RESPONSE | {"citations": _RESPONSE["citations"][1:]}):
        monkeypatch.setattr(analysis, "_infer", lambda *args: item)
        assert analysis.infer_candidate(_CHANGES, "", None, Path("")) is None
