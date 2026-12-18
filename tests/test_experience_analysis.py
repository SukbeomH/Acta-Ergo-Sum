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
