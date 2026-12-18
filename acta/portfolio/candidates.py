"""Local review candidates bound to observed commits and optional associated PRs."""
from __future__ import annotations

from collections import defaultdict
import re

from .experience import _identities, _other_private_names
from .privacy import findings
from .source import digest
from .workspace import Portfolio, _current, _evidence_stamp

_TEXT = ("title", "problem", "solution", "skills", "validation")
_FIELDS = {*_TEXT, "kind", "origin", "project_id", "evidence_ids", "file_indices", "test_indices"}


def validate_state(state: dict, row: dict) -> None:
    """The collector resolves PR membership via the commit's associated PRs."""
    if not isinstance(row, dict) or row.keys() != _FIELDS:
        raise ValueError("Unexpected candidate fields")
    pid = row["project_id"]
    project = state["projects"].get(pid) if isinstance(pid, str) else None
    if (not project or not project["selected"] or project["provisional"]
            or project["visibility"] not in ("private", "public")):
        raise ValueError("Select a verified repository first")
    ids = row["evidence_ids"]
    if not isinstance(ids, list) or len(ids) not in (1, 2):
        raise ValueError("Expected one commit and optionally one associated pull request")
    for key, kind in zip(ids, ("commit", "pull_request")):
        e = state["evidence"].get(key) if isinstance(key, str) else None
        if (not e or e["project_id"] != pid or e["kind"] != kind or e["provisional"]
                or e["visibility"] != project["visibility"] or not e["last_observed_at"]
                or e["availability"] != "available" or e.get("last_attempt", {}).get("outcome") == "failed"):
            raise ValueError("Check the selected repository and current evidence")
    if (row["origin"] not in ("rules", "local_model") or not isinstance(row["kind"], str)
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", row["kind"])):
        raise ValueError("Invalid analysis origin or category")
    for name in ("file_indices", "test_indices"):
        indices = row[name]
        if not isinstance(indices, list) or any(type(i) is not int or i < 0 for i in indices):
            raise ValueError("Expected nonnegative file indices")
    if not row["file_indices"]:
        raise ValueError("Provide the supporting file indices")
    if row["validation"] and not row["test_indices"]:
        raise ValueError("Provide supporting test changes for validation text")
    # Project and evidence identity checks match the later experience review.
    source = {"id": "", "project_id": pid, "history": [{"payload": {"evidence_ids": ids}}]}
    names = _identities(state, source) + sorted(_other_private_names(state, pid))
    content = {k: row[k] for k in _TEXT}
    # Repeat a checked field to satisfy the review form without inferring authorship.
    if errors := findings(dict(content, role=content["title"]), names):
        raise ValueError("; ".join(errors))


def _stamp(state, row):
    return digest([_evidence_stamp(state["evidence"][key]) for key in row["evidence_ids"]])


def save(p: Portfolio, rows: list[dict], revision: int) -> list[str]:
    """Replace only generated suggestions. Keep independently edited claims intact."""
    def action(state):
        keys = []
        for row in rows:
            validate_state(state, row)
            key = "cand_" + digest([row["evidence_ids"][0], row["kind"]])[:32]
            state.setdefault("candidates", {})[key] = {"row": row, "stamp": _stamp(state, row)}
            if key not in keys:
                keys.append(key)
        return keys
    return p.store.change(revision, action)


def _current_source(state, item):
    try:
        validate_state(state, item["row"])
    except ValueError:
        return False
    return _stamp(state, item["row"]) == item["stamp"]


def _summary(state, key):
    item = state["candidates"][key]
    if not _current_source(state, item):
        return {"id": key, "state": "needs_review"}
    row = item["row"]
    return {"id": key, "state": "candidate", "origin": row["origin"],
            **{k: row[k] for k in _TEXT}, "file_count": len(row["file_indices"]),
            "test_count": len(row["test_indices"]), "evidence_count": len(row["evidence_ids"])}


def list_candidates(p: Portfolio) -> list[dict]:
    _, state = p.store.read()
    return [_summary(state, key) for key in state.get("candidates", {})]


def details(p: Portfolio, key: str) -> dict:
    """Private provenance view. Source locations are never part of a summary."""
    revision, state = p.store.read()
    row = state.get("candidates", {})[key]["row"]
    evidence = [{k: state["evidence"][eid][k] for k in ("id", "kind", "locator")}
                for eid in row["evidence_ids"]]
    return {**_summary(state, key), "revision": revision, "evidence": evidence,
            **{k: row[k] for k in ("project_id", "kind", "evidence_ids", "file_indices", "test_indices")}}


def groups(p: Portfolio) -> list[dict]:
    _, state = p.store.read()
    matches = defaultdict(dict)
    for key, item in state.get("candidates", {}).items():
        if _current_source(state, item):
            row = item["row"]
            for skill in re.split(r"[,·，]", row["skills"]):
                if skill.strip():
                    matches[skill.strip().casefold()][key] = row["project_id"]
    return [{"skill": skill, "candidate_ids": sorted(keys), "project_count": len(set(keys.values()))}
            for skill, keys in sorted(matches.items()) if len(set(keys.values())) > 1]


def promote(p: Portfolio, key: str, role: str, scope: str, revision: int) -> str:
    """Create a private draft, preserving a link to this exact suggestion."""
    from .wizard import _Proposal
    if not isinstance(role, str) or not role.strip() or scope not in ("individual", "team"):
        raise ValueError("Specify your own role and scope")

    def action(state):
        item = state.get("candidates", {})[key]
        if not _current_source(state, item):
            raise ValueError("Candidate needs review; analyze its sources again")
        row = item["row"]
        stamp = digest(item)
        for cid, claim in state["claims"].items():
            link = claim.get("candidate")
            if link and link["id"] == key and link["digest"] == stamp:
                current = _current(claim)
                if (not claim.get("rejected") and current["id"] == link["revision"]
                        and current["payload"]["role"] == role.strip() and current["payload"]["scope"] == scope):
                    return cid
                raise ValueError("Candidate already promoted. Review the existing claim before editing it.")
        staged = Portfolio(p.path)
        staged.store = _Proposal(state)
        doc = dict(role=role, scope=scope, problem=row["problem"], action=row["solution"],
                   statement=row["solution"], disclosure="private", evidence_ids=row["evidence_ids"])
        cid = staged.edit_claim(row["project_id"], doc, staged.revision)
        state["claims"][cid]["candidate"] = {"id": key, "digest": stamp,
                                             "revision": _current(state["claims"][cid])["id"]}
        return cid
    return p.store.change(revision, action)


def promoted_fields(state: dict, claim_id: str) -> dict:
    claim = state["claims"][claim_id]
    link = claim.get("candidate")
    if not link or link["revision"] != _current(claim)["id"]:
        return {}
    item = state.get("candidates", {}).get(link["id"])
    if not item or link["digest"] != digest(item) or not _current_source(state, item):
        return {}
    return {key: item["row"][key] for key in ("title", "validation", "skills")}
