import json
from unittest.mock import patch

import pytest

from acta.client import GitHubAPIError
from acta.portfolio import candidates, experience
from acta.portfolio.mining import scan
from acta.portfolio.workspace import Portfolio
from tests.test_portfolio import project, resource, snapshot
from tests.test_portfolio_cli import invoke


class Client:
    user = "USER_1"
    fail = False

    def rest(self, path, **kwargs):
        if path == "/user":
            return {"node_id": self.user}
        if self.fail and "/NightVault/" in path:
            raise GitHubAPIError("NightVault private detail")
        if path.endswith("/pulls"):
            return [{"node_id": "PR_1", "user": {"node_id": self.user},
                     "base": {"repo": {"node_id": "REPO_1"}}}]
        return {"sha": path.split("/")[-1], "author": {"node_id": self.user},
                "parents": [{}], "commit": {"message": "private change"},
                "files": [{"filename": "confidential.py", "patch":
                           "@@ -1 +1 @@\n-return x or default\n+return x if x is not None else default"}]}


@pytest.fixture
def source(tmp_path):
    items = []
    for i, name in enumerate(["Acme/NightVault", "Other/BoardRoom"], start=1):
        repo = f"REPO_{i}"
        sha = str(i) * 40
        commit = resource(f"commit:github:{repo}:{sha}", repo, name, visibility="private")
        commit.update(kind="commit", locator=f"https://github.com/{name}/commit/{sha}",
                      fields={"message": "private change", "date": "2026-01-01"})
        items.extend([project(repo, name, "private"), commit,
                      resource(f"PR_{i}", repo, name, "private PR", "private")])
    p = Portfolio.create(tmp_path / "portfolio", source=tmp_path / "source", snapshot=snapshot(tmp_path, items))
    ids = [row["id"] for row in p.projects()]
    for pid in ids:
        p.select(pid, "local", "private", p.revision)
    return p, ids


def test_batch_cli_and_human_handoff(source):
    p, ids = source
    with patch("acta.portfolio.mining.GitHubClient", return_value=Client()):
        result = invoke(p.path, "experience", "scan", "--project", ids[0], "--project", ids[1])
    assert result.exit_code == 0, result.output
    stats = json.loads(result.output)
    assert stats["scanned"] == 2 and stats["associated"] == 1
    assert len(stats["candidate_ids"]) == 2
    assert sorted(r["evidence_count"] for r in candidates.list_candidates(p)) == [1, 2]
    assert "confidential.py" not in json.dumps(p.store.read())
    assert not p.reviews()
    key = stats["candidate_ids"][0]
    cid = candidates.promote(p, key, "조건 처리", "individual", p.revision)
    with pytest.raises(ValueError):
        experience.create(p, cid, p.revision)
    p.confirm_claim(cid, p.revision, p.claim_review(cid)["digest"])
    exp = experience.create(p, cid, p.revision)
    view = experience.inspect(p, exp)
    assert view["state"] == "draft"
    assert view["content"]["title"] == candidates.details(p, key)["title"]
    assert "private" not in view["document"] and "github" not in view["document"]


def test_partial_success_and_account_isolation(source):
    p, ids = source
    client = Client()
    client.user = "OTHER"
    with pytest.raises(ValueError):
        scan(p, ids, 1, client=client)
    assert not candidates.list_candidates(p)
    client.user = "USER_1"
    client.fail = True
    result = scan(p, ids, 1, client=client)
    assert result["failed"] == 1 and len(result["candidate_ids"]) == 1
    assert "NightVault" not in str(result)
    client.fail = False
    result = scan(p, ids, 1, client=client)
    assert result["failed"] == 0 and len(candidates.list_candidates(p)) == 2


def test_model_rejection_preserves_rules(source):
    p, ids = source
    with patch("acta.portfolio.mining.infer_candidate", side_effect=ValueError("private data")):
        stats = scan(p, ids, 1, p.path / "local.gguf", client=Client())
    assert stats["model_failed"] == 2 and len(stats["candidate_ids"]) == 2
    assert "private data" not in str(stats)
