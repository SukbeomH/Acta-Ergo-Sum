"""Local, plain-text projection of a private contribution for human review."""
from __future__ import annotations

import re
import unicodedata

_LABELS = {
    "title": "제목", "problem": "문제", "role": "본인 역할", "cause": "원인",
    "solution": "해결 방법", "validation": "검증", "result": "결과", "skills": "관련 역량",
}
FIELDS = tuple(_LABELS)
_REQUIRED = {"title", "problem", "role", "solution"}
_REWRITE = "〈수정 필요〉"

# Never echo a match in diagnostic messages. A match may itself be a secret.
_RULES = (
    ("링크·경로·계정", re.compile(r"[@/\\]|\w[.。](?:[a-zA-Z]{2,}|[가-힣]{2,})|\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("원본 식별자", re.compile(
        r"(?i)(?<![a-z0-9])[0-9a-f]{7,64}(?![a-z0-9])|[a-z]+[-:]\d+|"
        r"\b(?:pr|issue|commit)\s*\d+|[a-z0-9]{24,}")),
    ("코드·서식", re.compile(
        r"[<>{}\[\]`#_*~&=|$]|::|[a-z][A-Z][a-z]+[A-Z]|[a-z]+[A-Z][a-z]+\s*\("
        r"|[a-z]+(?:Service|Controller|Repository|Handler|Client|Id|Token|Secret|Key)(?![a-z])"
        r"|[a-zA-Z]+\(\)|^\s*(?:[-+]\s|\d+[.)]\s)")),
    ("수치·날짜", re.compile(r"\d|%")),
)


def _plain(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def _compact(value: str) -> str:
    return "".join(c for c in _plain(value) if c.isalnum())


def _risks(value: str, identities: list[str]) -> list[str]:
    text = unicodedata.normalize("NFKC", value)
    reasons = []
    if _REWRITE in text:
        reasons.append("일반화 필요")
    if any(unicodedata.category(c)[0] in "CM" or c in "\u2028\u2029" for c in text):
        reasons.append("숨은 문자·줄바꿈")
    compact = _compact(text)
    for identity in identities:
        key = _compact(identity)
        if not key:
            continue
        if len(key) <= 2 and key.isascii():
            pattern = r"[^a-z0-9]*".join(key)
            matched = re.search(r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])", _plain(text))
        else:
            matched = key in compact
        if matched:
            reasons.append("프로젝트 식별 정보")
            break
    reasons.extend(reason for reason, pattern in _RULES if pattern.search(text))
    return reasons


def generalize(claim_payload: dict, identities: list[str]) -> dict[str, str]:
    """Seed a local draft from authored fields only. Withhold risky fields in full."""
    content = dict.fromkeys(FIELDS, "")
    content["title"] = "문제 해결 경험"
    for target, source in (("problem", "problem"), ("role", "role"),
                           ("solution", "action"), ("result", "result")):
        value = claim_payload.get(source, "").strip()
        content[target] = _REWRITE if _risks(value, identities) else value
    return content


def findings(content: dict, identities: list[str]) -> list[str]:
    if not isinstance(content, dict) or content.keys() - _LABELS.keys():
        return ["허용된 공개 항목만 입력하세요."]
    errors = []
    for key, label in _LABELS.items():
        value = content.get(key, "")
        if not isinstance(value, str) or (key in _REQUIRED and not value.strip()):
            errors.append(f"{label} 항목에 텍스트를 입력하세요.")
            continue
        errors.extend(f"{label} 항목 확인 ({reason})" for reason in _risks(value, identities))
    return errors


def render(content: dict) -> str:
    """Construct new Markdown, without provenance, metadata or historical versions."""
    errors = findings(content, [])
    if errors:
        raise ValueError("; ".join(errors))
    parts = ["# " + content["title"].strip()]
    for key in FIELDS[1:]:
        value = content.get(key, "").strip()
        if value:
            parts.append(f"## {_LABELS[key]}\n\n{value}")
    return "\n\n".join(parts) + "\n"
