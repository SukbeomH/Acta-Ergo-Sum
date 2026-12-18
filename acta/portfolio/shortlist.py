"""Read-only review queue. Never combine separate projects into one claim."""
from __future__ import annotations

import re

from . import candidates, priority, similarity
from .source import digest


def _commits(row):
    return [s["evidence_id"] for s in row["steps"]] if "steps" in row else row["evidence_ids"][:1]


def shortlist(p, *, limit=None, skill=None, include_reviewed=False):
    if limit is not None and limit < 1:
        raise ValueError("Choose a positive limit")
    _, state = p.store.read()
    decisions = {}
    for claim in state["claims"].values():
        link = claim.get("candidate")
        if link:
            decisions[link["id"], link["digest"]] = "rejected" if claim.get("rejected") else "adopted"

    rows, assessments, status = {}, {}, {}
    stale = 0
    completeness = state.get("partial_commits", {})
    for key, item in state.get("candidates", {}).items():
        if not candidates._current_source(state, item):
            stale += 1
            continue
        row = item["row"]
        if skill and skill.strip().casefold() not in {
            tag.strip().casefold() for tag in re.split(r"[,·，]", row["skills"])
        }:
            continue
        rows[key] = row
        status[key] = decisions.get((key, digest(item)), "pending")
        partial = item.get("partial", False) or any(completeness.get(e) for e in _commits(row))
        assessment = priority.assess(row, partial=partial)
        if "partial" not in item and any(e not in completeness for e in _commits(row)):
            assessment["cautions"].append("변경분 누락 여부 미확인")
        assessments[key] = assessment

    def order(key):
        return (-assessments[key]["score"], rows[key]["origin"] != "codex", rows[key]["title"], key)

    results = []
    skipped = 0
    for group in similarity.cluster(rows):
        reviewed = (any(status[k] == "adopted" for k in group)
                    or all(status[k] == "rejected" for k in group))
        if reviewed and not include_reviewed:
            skipped += 1
            continue
        members = sorted(group, key=order)
        best = next((k for k in members if status[k] != "rejected"), members[0])
        results.append({
            "representative": candidates._summary(state, best),
            **assessments[best],
            "skills": sorted({tag.strip() for k in members for tag in re.split(r"[,·，]", rows[k]["skills"])
                              if tag.strip()}),
            "project_count": len({rows[k]["project_id"] for k in members}),
            "commit_count": len({eid for k in members for eid in _commits(rows[k])}),
            "members": [{"id": k, "score": assessments[k]["score"], "status": status[k]} for k in members],
        })
    results.sort(key=lambda g: order(g["representative"]["id"]))
    return dict(candidate_count=len(rows), group_count=len(results) + skipped, reviewed_hidden=skipped,
                stale_excluded=stale, groups=results[:limit])
