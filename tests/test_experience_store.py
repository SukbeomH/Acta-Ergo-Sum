"""A private source remains private when a separately reviewed experience is shared."""
import pytest

from acta.portfolio import experience as exp
from acta.portfolio.store import Conflict
from acta.portfolio.workspace import Portfolio
from tests.test_portfolio import contribution, project, resource, snapshot

NAME = "AcmeCorp/SecretOrders"


def approve(p, key):
    view = exp.inspect(p, key)
    exp.confirm(p, key, view["revision"], view["digest"])


@pytest.fixture
def private(tmp_path):
    data = snapshot(tmp_path, [project(name=NAME, visibility="private"),
                               resource(name=NAME, body="confidential discussion", visibility="private")])
    p = Portfolio.create(tmp_path / "portfolio", source=tmp_path / "source", snapshot=data)
    pid = p.projects()[0]["id"]
    p.select(pid, "internal notes", "private", p.revision)
    eid = next(e["id"] for e in p.evidence() if e["kind"] == "pull_request")
    doc = contribution(eid)
    doc.update(disclosure="private", statement="AcmeCorp confidential statement")
    cid = p.edit_claim(pid, doc, p.revision)
    with pytest.raises(ValueError):
        exp.create(p, cid, p.revision)
    p.confirm_claim(cid, p.revision, p.claim_review(cid)["digest"])
    return p, cid, eid, exp.create(p, cid, p.revision)


@pytest.mark.parametrize("fmt,filename", [("portfolio", "experience.md"), ("resume", "resume.md"),
                                          ("interview", "interview.md")])
def test_private_export_is_all_or_nothing(private, tmp_path, fmt, filename):
    p, cid, eid, first = private
    second = exp.create(p, cid, p.revision)
    approve(p, first)
    output = tmp_path / "published"
    with pytest.raises(ValueError):
        exp.export(p, first, output, format=fmt, additional=(second,))
    assert not output.exists()
    exp.edit(p, second, {**exp.inspect(p, second)["content"], "title": "Another experience"}, p.revision)
    approve(p, second)
    path = exp.export(p, first, output, format=fmt, additional=(second,))
    assert list(output.iterdir()) == [output / filename]
    document = path.read_text()
    assert "Implemented cache" in document and "Another experience" in document
    for secret in ("AcmeCorp", "SecretOrders", "github", "alice", "confidential", "internal notes", eid, cid, first):
        assert secret not in document
    assert p.projects()[0]["visibility"] == p.projects()[0]["disclosure"] == "private"
    assert p.evidence_item(eid)["visibility"] == p.claim_review(cid)["claim"]["disclosure"] == "private"
    with pytest.raises(FileExistsError):
        exp.export(p, first, output, format=fmt)
    assert path.read_text() == document


def test_stale_approval_and_source_updates(private, tmp_path):
    p, cid, eid, key = private
    approve(p, key)
    view = exp.inspect(p, key)
    other = Portfolio.open(p.path)
    exp.edit(other, key, {**view["content"], "title": "Cache design"}, view["revision"])
    with pytest.raises(Conflict):
        exp.edit(p, key, view["content"], view["revision"])
    with pytest.raises(ValueError):
        exp.confirm(p, key, p.revision, view["digest"])
    assert exp.inspect(p, key)["state"] == "needs_review"
    approve(p, key)
    p.edit_evidence(eid, {"excerpt": "Revised notes", "disclosure": "private"}, p.revision)
    assert exp.inspect(p, key)["blocking"]
    p.confirm_claim(cid, p.revision, p.claim_review(cid)["digest"])
    assert exp.inspect(p, key)["state"] == "needs_review"
    approve(p, key)
    p.reject_claim(cid, p.revision)
    with pytest.raises(ValueError):
        exp.export(p, key, tmp_path / "published")


@pytest.mark.parametrize("outcome", ["not_resolvable", "failed"])
def test_lost_access_retains_text_but_blocks_export(private, tmp_path, outcome):
    p, _, eid, key = private
    approve(p, key)
    previous = exp.inspect(p, key)
    p.apply_probe(eid, {"outcome": outcome, "at": "2026-11-06T00:00:00Z"}, p.revision)
    view = exp.inspect(p, key)
    assert view["content"] == previous["content"]
    assert view["state"] == "needs_review" and not view["document"]
    with pytest.raises(ValueError):
        exp.export(p, key, tmp_path / "published")


def test_previous_and_new_identities_block_approval(private, tmp_path):
    p, _, _, key = private
    approve(p, key)
    new = "ChangedOrg/RenamedService"
    data = snapshot(tmp_path, [project(name=new, visibility="private"),
                               resource(name=new, body="confidential discussion", visibility="private")], token="s2")
    p.import_collection(data, p.revision)
    assert exp.inspect(p, key)["state"] == "needs_review"
    content = exp.inspect(p, key)["content"]
    for token in ("AcmeCorp", "SecretOrders", "ChangedOrg", "RenamedService", "alice"):
        exp.edit(p, key, {**content, "validation": token}, p.revision)
        view = exp.inspect(p, key)
        assert view["blocking"] and not view["document"]
        with pytest.raises(ValueError):
            approve(p, key)
    with pytest.raises(ValueError):
        exp.edit(p, key, {**content, "url": "https://internal"}, p.revision)


def test_manual_source_is_local_only(tmp_path):
    p = Portfolio.create(tmp_path / "portfolio")
    pid = p.add_project("SecretOrders", p.revision)
    p.select(pid, "internal", "private", p.revision)
    doc = contribution(None)
    doc.update(evidence_ids=[], disclosure="private", manual_evidence={"excerpt": "staff notes", "disclosure": "private"})
    cid = p.edit_claim(pid, doc, p.revision)
    p.confirm_claim(cid, p.revision, p.claim_review(cid)["digest"])
    key = exp.create(p, cid, p.revision)
    approve(p, key)
    with pytest.raises(ValueError):
        exp.export(p, key, p.path / "public")
    result = exp.export(p, key, tmp_path / "public").read_text()
    assert "staff notes" not in result and "SecretOrders" not in result


def test_cross_project_identity_is_checked_before_suggestion_and_publication(private, tmp_path):
    p, _, _, key = private
    content = exp.inspect(p, key)["content"] | {"validation": "Checked BlueVault access"}
    exp.edit(p, key, content, p.revision)
    approve(p, key)
    p.add_project("Unrelated", p.revision)
    assert exp.inspect(p, key)["state"] == "confirmed"
    p.add_project("OtherOrg/BlueVault", p.revision)
    assert exp.check_proposal(p.store.read()[1], key, content)
    assert exp.inspect(p, key)["state"] == "needs_review"
    with pytest.raises(ValueError):
        exp.export(p, key, tmp_path / "published")
    assert not (tmp_path / "published").exists()
