"""Latest private scan and its anonymous, evidence-bound discovery view."""
from __future__ import annotations

from collections import Counter
from secrets import token_hex
import re

from . import candidates
from .source import digest


def observe(info, change, partial):
    if change and change["sources"]:
        reason = "isolated_source"
    elif change:
        reason = "test_with_source" if info["file_indices"] else "test_only"
    else:
        reason = "unrecognized_source" if info["file_indices"] else "no_supported_change"
    return dict(info, reason=reason, partial=partial)


def snapshot(state, observations, baseline, covered):
    reasons = Counter()
    pending = {}
    paired = partial = 0
    for eid, info in observations.items():
        if eid in baseline:
            continue
        reasons[info["reason"]] += 1
        partial += info["partial"]
        if not info["file_indices"] or not info["test_indices"]:
            continue
        paired += 1
        if eid in covered or not info["signals"]:
            continue
        pending[token_hex(12)] = dict(info, stamp=candidates._stamp(state, info))
    return dict(scanned=len(observations), baseline=len(baseline), rules=len(covered),
                partial_commits={eid: info["partial"] for eid, info in observations.items()},
                gaps=dict(reasons), paired=paired, partial=partial, pending=pending)


def _scan(state):
    if "latest_scan" not in state:
        raise ValueError("Run experience scan first")
    return state["latest_scan"]


def _active(state):
    return {item["row"]["evidence_ids"][0] for item in state.get("candidates", {}).values()
            if item["row"]["kind"] == "codex_discovery" and candidates._current_source(state, item)}


def _current(state, item):
    project = state["projects"].get(item["project_id"])
    if not project or not project["selected"] or project["visibility"] != "private" or project["provisional"]:
        return False
    for eid in item["evidence_ids"]:
        e = state["evidence"].get(eid)
        if not e or e["availability"] != "available" or e.get("last_attempt", {}).get("outcome") == "failed":
            return False
    return candidates._stamp(state, item) == item["stamp"]


def report(p, *, gaps=False):
    _, state = p.store.read()
    scan = _scan(state)
    if gaps:
        return dict(reasons=scan["gaps"], source_with_assertions=scan["paired"],
                    possibly_incomplete=scan["partial"])
    active = _active(state)
    extra = sum(item["evidence_ids"][0] in active and _current(state, item)
                for item in scan["pending"].values())
    return dict(scanned=scan["scanned"], baseline=scan["baseline"], with_rules=scan["rules"],
                discovered=extra, covered=scan["rules"] + extra,
                uncovered=scan["scanned"] - scan["rules"] - extra)


def packet(p):
    _, state = p.store.read()
    active = _active(state)
    result = []
    for key, item in _scan(state)["pending"].items():
        if item["evidence_ids"][0] in active or not _current(state, item):
            continue
        # Only local ordinal citations leave the workspace, never GitHub file indices.
        signals = [dict(ref=i, before=s["before"], after=s["after"])
                   for i, s in enumerate(item["signals"]) if s["after"]]
        if signals:
            result.append(dict(id=key, digest=digest(item), partial=item["partial"], signals=signals))
    return {"discoveries": result}


def apply(p, data):
    revision, state = p.store.read()
    pending = _scan(state)["pending"]
    entries = data.get("discoveries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries or set(data) != {"discoveries"}:
        raise ValueError("Expected a nonempty discoveries list")
    active = _active(state)
    rows = []
    fields = {"title", "problem", "solution", "skills"}
    for edit in entries:
        if not isinstance(edit, dict) or set(edit) != fields | {"id", "digest", "refs"}:
            raise ValueError("Invalid discovery fields")
        key = edit["id"]
        item = pending.get(key) if isinstance(key, str) else None
        if (not item or digest(item) != edit["digest"] or not _current(state, item)
                or item["evidence_ids"][0] in active):
            raise ValueError("Duplicate or stale discovery. Request a fresh packet.")
        active.add(item["evidence_ids"][0])
        signals, refs = item["signals"], edit["refs"]
        if (not isinstance(refs, list) or not refs
                or any(type(i) is not int or not 0 <= i < len(signals) or not signals[i]["after"] for i in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError("Cite distinct signals from this discovery")
        text = {k: edit[k] for k in fields}
        if (any(not isinstance(v, str) or len(v) > 400 or not re.fullmatch(r"[가-힣][가-힣 .,·()\-]*", v)
                for v in text.values()) or "추정" not in text["problem"]):
            raise ValueError("Use Korean text and mark the inferred problem as 추정")
        rows.append(dict(text, citations=refs, origin="codex", kind="codex_discovery", project_id=item["project_id"],
                         evidence_ids=item["evidence_ids"], file_indices=sorted({signals[r]["index"] for r in refs}),
                         test_indices=item["test_indices"], validation="같은 커밋에서 테스트 검증문 변경을 확인했습니다."))
    return candidates.save(p, rows, revision)
