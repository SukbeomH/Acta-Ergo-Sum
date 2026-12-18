"""Exchange anonymized suggestions with an interactive Codex session."""
from __future__ import annotations

import re

from . import candidates
from .source import digest
from .workspace import Portfolio

_EDITABLE = ("title", "problem", "solution", "skills")
_FIELDS = {"id", "digest", *_EDITABLE}


def packet(p: Portfolio) -> dict:
    """Use the candidate list's safe projection and bind it to the same snapshot."""
    _, state = p.store.read()
    rows = []
    for key, item in state.get("candidates", {}).items():
        summary = candidates._summary(state, key)
        if summary["state"] == "candidate" and summary["origin"] != "codex":
            rows.append({"id": key, "digest": digest(item), **{k: summary[k] for k in _EDITABLE}})
    return {"candidates": rows}


def apply_review(p: Portfolio, data: dict) -> list[str]:
    """Validate a subset atomically. Copy evidence only from the local workspace."""
    if (not isinstance(data, dict) or data.keys() != {"candidates"}
            or not isinstance(data["candidates"], list) or not data["candidates"]):
        raise ValueError("Expected a nonempty Codex candidate list")
    revision, state = p.store.read()
    rows, seen = [], set()
    for review in data["candidates"]:
        if not isinstance(review, dict) or review.keys() != _FIELDS or not isinstance(review["id"], str):
            raise ValueError("Invalid Codex review fields")
        key = review["id"]
        item = state.get("candidates", {}).get(key)
        if (key in seen or not item or review["digest"] != digest(item)
                or item["row"]["origin"] == "codex" or not candidates._current_source(state, item)):
            raise ValueError("Duplicate or outdated candidate. Request a fresh packet.")
        seen.add(key)
        edits = {k: review[k] for k in _EDITABLE}
        if any(not isinstance(v, str) or len(v) > 400 or not re.search("[가-힣]", v) for v in edits.values()):
            raise ValueError("Use Korean plain text of up to 400 characters per field")
        original = item["row"]
        if original["kind"] == "sequence" and "추정" in original["problem"] and "추정" not in edits["problem"]:
            raise ValueError("Keep inferred design intent marked as 추정 in the problem")
        rows.append(dict(original, **edits, kind="codex_" + original["kind"], origin="codex"))
    # save repeats the privacy and evidence checks under a revision guard.
    return candidates.save(p, rows, revision)
