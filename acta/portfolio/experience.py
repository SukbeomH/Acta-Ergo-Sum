"""Local claim provenance and separate approval of generalised experience text."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .privacy import FIELDS, findings, generalize, render
from .source import digest
from .workspace import Portfolio, _append, _claim_stamp, _claim_state, _current, _text, identifier, now


def _identities(state: dict, claim: dict) -> list[str]:
    project = state["projects"][claim["project_id"]]
    subject = state["subject"] or {}
    names = {project["source_name"], project.get("label"), subject.get("login")}
    names.update(r["payload"].get("label") for r in project.get("history", []))
    tokens = {project["id"], claim["id"]}
    keys = [project["source_key"], subject.get("key")]
    for evidence_id in _current(claim)["payload"]["evidence_ids"]:
        evidence = state["evidence"][evidence_id]
        keys.append(evidence["source_key"])
        tokens.add(evidence_id)
        if locator := evidence["locator"]:
            tokens.add(locator)
            parts = unquote(urlsplit(locator).path).strip("/").split("/")
            names.update(parts[:2])
    for key in filter(None, keys):
        tokens.update((key, key.split(":")[-1]))
    for name in filter(None, names):
        tokens.add(name)
        tokens.update(name.split("/"))
    return sorted(tokens - {""})


def _other_private_names(state: dict, project_id: str) -> set[str]:
    """A shared technical experience may mention a second private project."""
    names = set()
    for key, project in state["projects"].items():
        if key == project_id or project["visibility"] == "public" and project["disclosure"] != "private":
            continue
        names.update(project["source_name"].split("/"))
        names.update(r["payload"].get("label") for r in project.get("history", []))
    return {name for name in names if name}


def check_proposal(state: dict, exp_id: str, content: dict) -> list[str]:
    """Check a complete suggestion before displaying it or approving its text."""
    item = state.get("experiences", {})[exp_id]
    claim = state["claims"][item["claim_id"]]
    identities = set(item["identities"]).union(_identities(state, claim))
    identities.update(_other_private_names(state, claim["project_id"]))
    return findings(content, sorted(identities))


def _source_errors(state: dict, claim: dict) -> list[str]:
    errors = []
    if not state["projects"][claim["project_id"]]["selected"]:
        errors.append("Select the source project first")
    if _claim_state(state, claim) != "confirmed":
        errors.append("Confirm the current source claim first")
    for key in _current(claim)["payload"]["evidence_ids"]:
        evidence = state["evidence"][key]
        if (evidence["availability"] != "available" or not evidence["last_observed_at"]
                or evidence.get("last_attempt", {}).get("outcome") == "failed"):
            errors.append("Source evidence unavailable or unverified; check the source again")
            break
    return errors


def _content(content: dict) -> dict:
    if not isinstance(content, dict) or set(content) - set(FIELDS):
        raise ValueError("Expected an experience document with allowed fields only")
    return {field: _text(content.get(field, ""), field, empty=True) for field in FIELDS}


def _public_content(claim: dict, content: dict) -> dict:
    # Attribution must survive every format, even after free-form edits.
    if _current(claim)["payload"]["scope"] == "team":
        return {**content, "role": "팀 성과 중 본인 역할 · " + content["role"]}
    return content


def create(p: Portfolio, claim_id: str, expected_revision: int) -> str:
    def action(state):
        claim = state["claims"][claim_id]
        if errors := _source_errors(state, claim):
            raise ValueError("; ".join(errors))
        identities = _identities(state, claim)
        content = generalize(_current(claim)["payload"], identities + sorted(_other_private_names(state, claim["project_id"])))
        if claim.get("candidate"):
            from .candidates import promoted_fields
            content.update(promoted_fields(state, claim_id))
        key = identifier("exp")
        item = {"id": key, "claim_id": claim_id, "history": [], "identities": identities, "confirmations": []}
        _append(item, _content(content), "xr")
        state.setdefault("experiences", {})[key] = item
        return key
    return p.store.change(expected_revision, action)


def edit(p: Portfolio, exp_id: str, content: dict, expected_revision: int) -> None:
    def action(state):
        item = state.get("experiences", {})[exp_id]
        claim = state["claims"][item["claim_id"]]
        item["identities"] = sorted(set(item["identities"]).union(_identities(state, claim)))
        _append(item, _content(content), "xr")
    p.store.change(expected_revision, action)


def inspect_state(state: dict, exp_id: str, revision: int | None = None) -> dict:
    item = state.get("experiences", {})[exp_id]
    claim = state["claims"][item["claim_id"]]
    project = state["projects"][claim["project_id"]]
    identities = sorted(set(item["identities"]).union(_identities(state, claim)))
    content = _current(item)["payload"]
    errors = _source_errors(state, claim) + check_proposal(state, exp_id, content)
    document = "" if errors else render(_public_content(claim, content))
    stamp = digest({"experience": _current(item)["id"], "document": document,
                    "claim": _claim_stamp(state, claim), "confirmation": claim.get("confirmation"),
                    "project_revision": _current(project)["id"], "visibility": project["visibility"],
                    "identities": identities})
    status = "draft"
    if item["confirmations"]:
        status = "confirmed" if not errors and item["confirmations"][-1]["digest"] == stamp else "needs_review"
    return {"id": exp_id, "claim_id": claim["id"], "project_id": project["id"], "revision": revision,
            "content": content, "state": status, "digest": stamp, "blocking": errors, "document": document}


def approved_content(state: dict, exp_id: str) -> dict:
    view = inspect_state(state, exp_id)
    if view["state"] != "confirmed":
        raise ValueError("Review and approve the current experience before export")
    return dict(_public_content(state["claims"][view["claim_id"]], view["content"]))


def inspect(p: Portfolio, exp_id: str) -> dict:
    revision, state = p.store.read()
    return inspect_state(state, exp_id, revision)


def confirm(p: Portfolio, exp_id: str, expected_revision: int, reviewed_digest: str) -> None:
    def action(state):
        view = inspect_state(state, exp_id, expected_revision)
        if view["blocking"]:
            raise ValueError("; ".join(view["blocking"]))
        if view["digest"] != reviewed_digest:
            raise ValueError("Experience changed; review the current document")
        if view["state"] != "confirmed":
            item = state["experiences"][exp_id]
            claim = state["claims"][item["claim_id"]]
            item["identities"] = sorted(set(item["identities"]).union(_identities(state, claim)))
            item["confirmations"].append({"digest": reviewed_digest, "at": now(), "actor": "local_user",
                                          "revision": _current(item)["id"], "claim_revision": _current(claim)["id"]})
    p.store.change(expected_revision, action)


def write_public_document(p: Portfolio, state: dict, output: Path, filename: str, document: str) -> Path:
    """Publish one approved file while the caller holds the workspace write lock."""
    if not filename or Path(filename).name != filename:
        raise ValueError("Expected a plain filename")
    directory = Path(output).resolve()
    roots = [p.path]
    if state["source"]:
        source = Path(state["source"])
        roots.append(source.parent if source.is_file() else source)
    if any(directory.is_relative_to(root) or root.is_relative_to(directory) for root in roots):
        raise ValueError("Use an export directory separate from the workspace and collection")
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    # A hard link publishes complete bytes without replacing any existing file.
    with tempfile.NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8") as stream:
        stream.write(document)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, target)
    return target


def export(p: Portfolio, exp_id: str, output: Path, *, format: str = "portfolio",
           additional: tuple[str, ...] = ()) -> Path:
    from .experience_formats import format_experiences

    filenames = {"portfolio": "experience.md", "resume": "resume.md", "interview": "interview.md"}
    if format not in filenames:
        raise ValueError("Unknown experience format")
    with p.store.transaction(write=True) as db:
        _, state = p.store.load(db)
        items = [approved_content(state, key) for key in dict.fromkeys((exp_id, *additional))]
        return write_public_document(p, state, output, filenames[format], format_experiences(items, format))
