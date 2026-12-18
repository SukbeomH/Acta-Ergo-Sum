"""Read a bounded set of authored changes. Raw responses live only during analysis."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from acta.client import GitHubAPIError, GitHubClient
from . import candidates, discovery, gap_rules, gap_signals, semantics, sequences
from .experience_analysis import infer_candidate
from .workspace import Portfolio, _current


def _available(e):
    return (not e["provisional"] and e["availability"] == "available" and e["last_observed_at"]
            and e.get("last_attempt", {}).get("outcome") != "failed")


def _sources(state, projects, limit):
    for pid in dict.fromkeys(projects):
        project = state["projects"].get(pid)
        if not project or not project["selected"] or project["provisional"] or project["visibility"] != "private":
            raise ValueError("Select a verified private project before scanning")
        name = project["source_name"]
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name) or name.split("/")[1] in {".", ".."}:
            raise ValueError("Invalid repository identity")
        commits, pulls = [], {}
        for e in state["evidence"].values():
            if e["project_id"] != pid or e["visibility"] != "private" or not _available(e):
                continue
            if e["kind"] == "commit":
                sha = e["locator"].rsplit("/", 1)[-1]
                if (re.fullmatch("[a-f0-9]{40}", sha)
                        and e["source_key"] == "github:commit:" + project["source_key"] + ":" + sha):
                    commits.append((_current(e)["payload"]["fields"].get("date") or "", sha, e["id"]))
            elif e["kind"] == "pull_request":
                pulls[e["source_key"]] = e
        yield project, sorted(commits, reverse=True)[:limit], pulls


def _associated(client, endpoint, project, pulls, user):
    if not pulls:
        return None
    rows = client.rest(endpoint + "/pulls", per_page=100)
    if not isinstance(rows, list):
        raise GitHubAPIError("Invalid associated pull requests")
    for row in rows:
        key = "github:" + str(row.get("node_id"))
        repo = (row.get("base") or {}).get("repo") or {}
        if (key in pulls and "github:" + str(repo.get("node_id")) == project["source_key"]
                and (row.get("user") or {}).get("node_id") == user):
            return pulls[key]
    return None


def scan(p: Portfolio, projects: list[str], limit: int, model: Path | None = None, *, client=None):
    if not projects or not 1 <= limit <= 100:
        raise ValueError("Choose projects and between one and a hundred commits per project")
    revision, state = p.store.read()
    sources = list(_sources(state, projects, limit))
    client = client or GitHubClient()
    try:
        user = client.rest("/user").get("node_id")
    except (GitHubAPIError, OSError):
        raise ValueError("Cannot verify the active GitHub account") from None
    if not user or (state["subject"] or {}).get("key") != "github:" + user:
        raise ValueError("Collection and active GitHub account differ")
    rows, observations, extensions = [], {}, {}
    stats = Counter(projects=len(sources), scanned=0, failed=0, unmatched=0, rejected=0, truncated=0,
                    skipped=0, associated=0, association_failed=0, model_failed=0, empty_projects=0)
    for project, commits, pulls in sources:
        changes = []
        if not commits:
            stats["empty_projects"] += 1
        for _, sha, eid in commits:
            endpoint = f"/repos/{project['source_name']}/commits/{sha}"
            try:
                data = client.rest(endpoint, per_page=100)
            except (GitHubAPIError, OSError):
                stats["failed"] += 1
                continue
            if (not isinstance(data, dict) or data.get("sha") != sha or not isinstance(data.get("files"), list)
                    or not all(isinstance(f, dict) for f in data["files"])):
                stats["failed"] += 1
                continue
            if (data.get("author") or {}).get("node_id") != user or len(data.get("parents", [])) > 1:
                stats["skipped"] += 1
                continue
            files = data["files"]
            stats["scanned"] += 1
            partial = len(files) == 100 or any(not f.get("patch") for f in files)
            if partial:
                stats["truncated"] += 1
            matches = [(m, "rules") for m in semantics.extract(files)]
            change = sequences.step(data, eid, [m for m, _ in matches])
            info = gap_signals.inspect_changes(files) if not matches else {
                "file_indices": [], "test_indices": [], "signals": []}
            observations[eid] = dict(discovery.observe(info, change, partial),
                                     project_id=project["id"], evidence_ids=[eid])
            if not matches and info["file_indices"]:
                extensions[eid] = gap_rules.extract(files)
            if not matches and not model and not change and not extensions.get(eid):
                stats["unmatched"] += 1
                continue
            try:
                pr = _associated(client, endpoint, project, pulls, user)
            except (GitHubAPIError, OSError):
                stats["association_failed"] += 1
                pr = None
            if pr:
                stats["associated"] += 1
                observations[eid]["evidence_ids"].append(pr["id"])
            if change:
                change["pr"] = pr["id"] if pr else None
                changes.append(change)
            if model:
                try:
                    suggestion = infer_candidate(files, data["commit"]["message"],
                                                 _current(pr)["payload"]["fields"] if pr else None, model)
                    if suggestion:
                        matches.append((suggestion, "local_model"))
                except ValueError:
                    stats["model_failed"] += 1
            if not matches:
                stats["unmatched"] += 1
            for change, origin in matches:
                row = dict(change, project_id=project["id"], evidence_ids=[eid] + ([pr["id"]] if pr else []),
                           origin=origin)
                try:
                    candidates.validate_state(state, row)
                except ValueError:
                    stats["rejected"] += 1
                else:
                    rows.append(row)
        for row in sequences.extract(project["id"], changes):
            try:
                candidates.validate_state(state, row)
            except ValueError:
                stats["rejected"] += 1
            else:
                rows.append(row)
    linked = {step["evidence_id"] for row in rows for step in row.get("steps", [])}
    singles = {row["evidence_ids"][0] for row in rows if "steps" not in row}
    baseline = linked | singles
    extra = set()
    for eid, matches in extensions.items():
        if eid in baseline:
            continue
        info = observations[eid]
        for match in matches:
            row = dict(match, origin="rules", project_id=info["project_id"], evidence_ids=info["evidence_ids"])
            try:
                candidates.validate_state(state, row)
            except ValueError:
                stats["rejected"] += 1
            else:
                rows.append(row)
                extra.add(eid)
    covered = baseline | extra
    scan_data = discovery.snapshot(state, observations, baseline, covered)
    stats.update(sequences=sum("steps" in r for r in rows), linked_commits=len(linked),
                 baseline=len(baseline), additional_commits=len(extra), covered_commits=len(covered),
                 uncovered=stats["scanned"] - len(covered))
    return {**stats, "candidate_ids": candidates.save(p, rows, revision, scan=scan_data)}
