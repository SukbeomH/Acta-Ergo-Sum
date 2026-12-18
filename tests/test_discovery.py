import json

import pytest

from acta.portfolio import candidates, discovery, mining
from tests.test_mining import Client, source
from tests.test_portfolio_cli import invoke


class DiscoveryClient(Client):
    def rest(self, path, **kwargs):
        result = super().rest(path, **kwargs)
        if path == "/user" or path.endswith("/pulls"):
            return result
        code = ("+if not math.isfinite(n):\n+    raise ValueError()" if "NightVault" in path else
                "+abc = tempfile.mkdtemp()\n+try:\n+    internal()\n+finally:\n+    shutil.rmtree(abc)")
        result["commit"]["committer"] = {"date": "2026-02-01T00:00:00Z"}
        result["files"] = [
            {"filename": "private.py", "patch": "@@ -1 +1 @@\n" + code},
            {"filename": "test_secret.py", "patch": "@@ -1 +1 @@\n+assert hidden()"},
        ]
        return result


def setup(p, ids):
    result = mining.scan(p, ids, 1, client=DiscoveryClient())
    assert result["additional_commits"] == 1 and result["uncovered"] == 1
    doc = invoke(p.path, "experience", "codex", "--discover")
    entry, = json.loads(doc.output)["discoveries"]
    assert not any(s in doc.output for s in ["private.py", "internal", "BoardRoom", "hidden", "abc ="])
    assert entry["signals"][0]["after"] == ["임시 디렉터리 생성", "종료 처리", "디렉터리 트리 삭제 시도"]
    return dict(id=entry["id"], digest=entry["digest"], refs=[0], title="작업 공간 정리",
                problem="임시 파일이 남지 않도록 한 것으로 추정됩니다.", solution="종료할 때 삭제를 시도했습니다.",
                skills="자원 관리")


def test_discovery_round_trip(source, tmp_path):
    p, ids = source
    entry = setup(p, ids)
    assert json.loads(invoke(p.path, "experience", "gaps").output)["reasons"] == {"test_with_source": 2}
    file = tmp_path / "result.json"
    file.write_text(json.dumps({"discoveries": [entry]}))
    result = invoke(p.path, "experience", "codex", "--apply", str(file))
    key, = json.loads(result.output)["candidate_ids"]
    assert not discovery.packet(p)["discoveries"] and not p.reviews()
    assert json.loads(invoke(p.path, "experience", "coverage").output) == dict(
        scanned=2, baseline=0, with_rules=1, discovered=1, covered=2, uncovered=0)
    trace = candidates.details(p, key)
    assert trace["file_indices"] == [0] and trace["test_indices"] == [1]
    assert trace["signals"][0]["after"][0] == "임시 디렉터리 생성"
    assert "shutil" not in json.dumps(p.store.read())
    mining.scan(p, ids, 1, client=DiscoveryClient())
    assert not discovery.packet(p)["discoveries"]
    assert candidates.details(p, key)["signals"] == trace["signals"]
    assert discovery.report(p)["covered"] == 2


def test_discovery_rejects_stale_or_unsafe_review(source):
    p, ids = source
    entry = setup(p, ids)
    before = p.store.read()
    for patch in [{"refs": []}, {"refs": [0, 0]}, {"refs": [False]}, {"refs": [-1]}, {"refs": [1]},
                  {"digest": "stale"}, {"title": "BoardRoom"}, {"problem": "확정"}, {"solution": "검토 50%"},
                  {"evidence_ids": []}, {"skills": "검토 https://example.com"}]:
        with pytest.raises(ValueError):
            discovery.apply(p, {"discoveries": [entry | patch]})
    with pytest.raises(ValueError):
        discovery.apply(p, {"discoveries": [entry, entry]})
    assert before == p.store.read()
    mining.scan(p, ids, 1, client=DiscoveryClient())
    with pytest.raises(ValueError):
        discovery.apply(p, {"discoveries": [entry]})
    fresh = setup(p, ids)
    item = p.store.read()[1]["latest_scan"]["pending"][fresh["id"]]
    p.edit_evidence(item["evidence_ids"][0], {"excerpt": "변경", "disclosure": "private"}, p.revision)
    assert not discovery.packet(p)["discoveries"]
    with pytest.raises(ValueError):
        discovery.apply(p, {"discoveries": [fresh]})
