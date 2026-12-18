"""Link adjacent authored commits using corroborating edits, never dates alone."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

from . import intent


def step(data, eid, matches):
    parents = data.get("parents", [])
    parent = parents[0].get("sha") if len(parents) == 1 else None
    files = data["files"]
    commit = data.get("commit") or {}
    message = commit.get("message") or ""
    date = (commit.get("committer") or {}).get("date")
    if not isinstance(date, str) or message.lower().startswith(("revert", "되돌리기")):
        return None
    info = intent.describe(message, files)
    if matches:
        change = matches[0]
        tests = set(change["test_indices"])
        if info and set(info["file_indices"]) & set(change["file_indices"]):
            tests.update(info["test_indices"])
        info = dict(action=change["solution"], intent=change["problem"], skills=change["skills"],
                    file_indices=change["file_indices"], test_indices=sorted(tests))
    if not info:
        return None
    try:
        time = datetime.fromisoformat(date)
    except ValueError:
        return None
    if not time.tzinfo:
        return None

    def paths(key):
        return {files[i]["filename"] for i in info[key]}

    return dict(info, sha=data["sha"], parent=parent, eid=eid, time=time,
                pr=None, sources=paths("file_indices"), tests=paths("test_indices"))


def _linked(a, b):
    if not timedelta() <= b["time"] - a["time"] <= timedelta(days=7):
        return False
    sources = a["sources"] & b["sources"]
    tests = a["tests"] & b["tests"]
    if a["pr"] and a["pr"] == b["pr"]:
        return bool(sources or tests)
    return bool(sources and tests)


def _row(pid, chain):
    steps = [dict(evidence_id=c["eid"], file_indices=c["file_indices"],
                  test_indices=c["test_indices"]) for c in chain]
    ids = [c["eid"] for c in chain]
    if chain[0]["pr"] and len({c["pr"] for c in chain}) == 1:
        ids.append(chain[0]["pr"])
    skills = list(dict.fromkeys(s for c in chain for s in c["skills"].split(", ")))
    actions = []
    for c in chain:
        if not actions or actions[-1] != c["action"]:
            actions.append(c["action"])
    if len(actions) == 1:
        actions.append("같은 영역을 다시 조정했습니다.")
    tests = sorted({i for c in chain for i in c["test_indices"]})
    goals = dict.fromkeys(c["intent"] for c in chain if c["file_indices"])
    return dict(project_id=pid, kind="sequence", origin="sequence", steps=steps, evidence_ids=ids,
                title=" · ".join(skills[:2]) + " 변경 과정", skills=", ".join(skills),
                problem=" ".join(goals), solution=" ".join(actions),
                validation="변경 과정에서 테스트 검증문도 수정했습니다." if tests else "",
                file_indices=sorted({i for c in chain for i in c["file_indices"]}), test_indices=tests)


def extract(pid, changes):
    """Keep unbranched parent chains. Require at least one production edit."""
    by_sha = {c["sha"]: c for c in changes}
    counts = Counter(c["parent"] for c in changes)
    following = {c["parent"]: c for c in changes if counts[c["parent"]] == 1
                 and c["parent"] in by_sha and _linked(by_sha[c["parent"]], c)}
    children = {c["sha"] for c in following.values()}
    for c in changes:
        if c["sha"] in children:
            continue
        chain = [c]
        while chain[-1]["sha"] in following:
            chain.append(following[chain[-1]["sha"]])
        if len(chain) > 1 and any(s["sources"] for s in chain):
            yield _row(pid, chain)
