"""Local, deterministic grouping for review. Never alter candidate evidence."""
from __future__ import annotations

from collections import defaultdict
import re
import unicodedata

# Preserve distinctions that could otherwise disappear in a long shared sentence.
_CONTRAST = re.compile(
    r"않|없|있|못|아닌|아니|제외|포함|취소|종료|삭제|저장|반환|재시도|"
    r"건너뛰|무시|허용|거부|차단|유지|제거|추가|시작|중단|성공|실패|증가|감소|초과|미만|이상|이하"
)


def _normalize(value: str) -> str:
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", value).casefold())


def _features(text):
    return (text, _CONTRAST.findall(text), set(zip(text, text[1:])))


def _close(a, b, threshold):
    if not a[0] or not b[0]:
        return False
    if a[0] == b[0]:
        return True
    if min(len(a[0]), len(b[0])) < 12 or a[1] != b[1]:
        return False
    return 2 * len(a[2] & b[2]) >= threshold * (len(a[2]) + len(b[2]))


def _lineage(row):
    # Same identity convention as candidates.save. A shared PR alone means nothing.
    commits = tuple(step["evidence_id"] for step in row.get("steps", ())) or (row["evidence_ids"][0],)
    kind = row["kind"]
    if row["origin"] == "codex" and kind != "codex_discovery":
        kind = kind.removeprefix("codex_")
    return row["project_id"], commits, kind


def cluster(rows: dict[str, dict]) -> list[list[str]]:
    """Fold revisions first, then require agreement with every distinct pair in a group."""
    originals = {_lineage(rows[k]): rows[k] for k in sorted(rows) if rows[k]["origin"] != "codex"}
    templates = defaultdict(list)
    for key in sorted(rows):
        row = rows[key]
        # Editorial rewrites stay with their original but cannot bridge two groups.
        if row["origin"] == "codex":
            row = originals.get(_lineage(row), row)
        signature = (_normalize(row["problem"]), _normalize(row["solution"]))
        templates[signature].append(key)

    groups = []
    for signature in sorted(templates):
        problem, solution = map(_features, signature)
        for group in groups:
            if all(_close(problem, p, 0.84) and _close(solution, s, 0.90) for p, s, _ in group):
                group.append((problem, solution, templates[signature]))
                break
        else:
            groups.append([(problem, solution, templates[signature])])
    return sorted(sorted(key for _, _, keys in group for key in keys) for group in groups)
