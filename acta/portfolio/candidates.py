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


def _check_indices(row):
    for name in ("file_indices", "test_indices"):
        indices = row[name]
        if not isinstance(indices, list) or any(type(i) is not int or i < 0 for i in indices):
            raise ValueError("Expected nonnegative file indices")


def _check_steps(row):
    steps = row["steps"]
    if not isinstance(steps, list) or not 2 <= len(steps) <= 100:
        raise ValueError("Expected two to a hundred ordered commits")
    for index, step in enumerate(steps):
        if (not isinstance(step, dict) or step.keys() != {"evidence_id", "file_indices", "test_indices"}
                or step["evidence_id"] != row["evidence_ids"][index]):
            raise ValueError("Each step must match its commit")
        _check_indices(step)
        if not step["file_indices"] and not step["test_indices"]:
            raise ValueError("Provide supporting changes for each step")
    for name in ("file_indices", "test_indices"):
        if row[name] != sorted({i for step in steps for i in step[name]}):
            raise ValueError("Inconsistent step indices")


def validate_state(state: dict, row: dict) -> None:
    """The collector resolves PR membership via the commit's associated PRs."""
    if not isinstance(row, dict):
        raise ValueError("Expected a candidate")
    kind, origin = row.get("kind"), row.get("origin")
    if (not isinstance(kind, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", kind)
            or origin not in ("rules", "local_model", "sequence", "codex")
            or (origin == "codex") != kind.startswith("codex_")
            or (origin == "sequence") != (kind == "sequence")):
        raise ValueError("Invalid analysis origin or category")
    sequence = kind in ("sequence", "codex_sequence")
    fields = _FIELDS | {"steps"} if sequence else _FIELDS
    if kind == "codex_discovery":
        fields = fields | {"citations"}
        citations = row.get("citations")
        if (not isinstance(citations, list) or not citations
                or any(type(i) is not int or i < 0 for i in citations)
                or len(set(citations)) != len(citations)):
            raise ValueError("Invalid discovery citations")
    if row.keys() != fields:
        raise ValueError("Unexpected candidate fields")
    pid = row["project_id"]
    project = state["projects"].get(pid) if isinstance(pid, str) else None
    if (not project or not project["selected"] or project["provisional"]
            or project["visibility"] not in ("private", "public")):
        raise ValueError("Select a verified repository first")
    ids = row["evidence_ids"]
    if not isinstance(ids, list) or not all(isinstance(k, str) for k in ids) or len(ids) != len(set(ids)):
        raise ValueError("Expected distinct evidence IDs")
    count = len(row["steps"]) if sequence and isinstance(row["steps"], list) else 1
    if len(ids) not in (count, count + 1):
        raise ValueError("Expected commits and optionally one associated pull request")
    if sequence:
        _check_steps(row)
    for index, key in enumerate(ids):
        kind = "commit" if index < count else "pull_request"
        e = state["evidence"].get(key) if isinstance(key, str) else None
        if (not e or e["project_id"] != pid or e["kind"] != kind or e["provisional"]
                or e["visibility"] != project["visibility"] or not e["last_observed_at"]
                or e["availability"] != "available" or e.get("last_attempt", {}).get("outcome") == "failed"):
            raise ValueError("Check the selected repository and current evidence")
    _check_indices(row)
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


def save(p: Portfolio, rows: list[dict], revision: int, *, scan=None) -> list[str]:
    """Replace only generated suggestions. Keep independently edited claims intact."""
    def action(state):
        if scan is not None:
            state.setdefault("partial_commits", {}).update(scan.get("partial_commits", {}))
            state["latest_scan"] = {k: v for k, v in scan.items() if k != "partial_commits"}
        keys = []
        for row in rows:
            validate_state(state, row)
            commits = [step["evidence_id"] for step in row["steps"]] if "steps" in row else row["evidence_ids"][0]
            key = "cand_" + digest([commits, row["kind"]])[:32]
            item = {"row": row, "stamp": _stamp(state, row)}
            if row["kind"] == "codex_discovery":
                source = next((v for v in state.get("latest_scan", {}).get("pending", {}).values()
                               if v["evidence_ids"] == row["evidence_ids"]), None)
                if (not source or source["stamp"] != item["stamp"]
                        or max(row["citations"]) >= len(source["signals"])):
                    raise ValueError("Missing discovery evidence")
                item["partial"] = source["partial"]
                item["signals"] = [source["signals"][i] for i in row["citations"]]
                if sorted({s["index"] for s in item["signals"]}) != row["file_indices"]:
                    raise ValueError("Incorrect source indices")
            state.setdefault("candidates", {})[key] = item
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
    steps = row.get("steps", [row])
    return {"id": key, "state": "candidate", "origin": row["origin"],
            **({"partial": item["partial"]} if "partial" in item else {}),
            **{k: row[k] for k in _TEXT}, "file_count": sum(len(step["file_indices"]) for step in steps),
            "test_count": sum(len(step["test_indices"]) for step in steps), "evidence_count": len(row["evidence_ids"])}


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
            **({"citations": row["citations"], "signals": state["candidates"][key]["signals"]}
               if "citations" in row else {}),
            **({"steps": row["steps"]} if "steps" in row else {}),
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
