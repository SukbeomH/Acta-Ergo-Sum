"""Format only reviewed experience fields. Never accept project or claim records."""
from .privacy import render


def format_experiences(items: list[dict], format: str) -> str:
    sections = []
    for item in items:
        document = render(item)
        if format == "portfolio":
            section = document.rstrip()
        elif format == "resume":
            detail = " ".join(filter(None, (item["solution"], item.get("result"))))
            section = f"- **{item['title']}** · {item['role']} — {detail}"
        elif format == "interview":
            prompts = [
                ("어떤 문제가 있었나요?", "problem"), ("직접 맡은 범위는 어디까지였나요?", "role"),
                ("원인을 어떻게 확인했나요?", "cause"), ("어떻게 해결했나요?", "solution"),
                ("다른 방법과 비교해 어떤 점을 고려했나요?", None),
                ("어떻게 검증했나요?", "validation"), ("결과는 무엇이었나요?", "result"),
            ]
            parts = ["# " + item["title"]]
            for question, key in prompts:
                answer = item.get(key, "") if key else ""
                parts.append(("## " + question + "\n\n" + answer).rstrip())
            section = "\n\n".join(parts)
        else:
            raise ValueError("Expected portfolio, resume or interview")
        sections.append(section)
    return ("\n" if format == "resume" else "\n\n---\n\n").join(sections) + "\n"
