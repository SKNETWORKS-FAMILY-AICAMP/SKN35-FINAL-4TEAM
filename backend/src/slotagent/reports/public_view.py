"""Read-only public report projection; stored report contracts remain unchanged."""


import re


def detectable_evidence_text(text: str) -> str:
    """Keep stored estimates intact; do not present impossible percentage-point targets as usable."""
    if text.startswith("최소 차이") and any(
            float(value) > 100 for value in re.findall(r"(-?\d+(?:\.\d+)?)%p", text)):
        return "최소 차이 · 현재 표본으로는 현실적으로 구별 가능한 차이를 산출하기 어려워요. 추가 문항이 필요합니다."
    return text


def public_content(content: dict) -> dict:
    """Drop only the report format discriminator, not nested evidence kinds."""
    projected = {key: value for key, value in content.items() if key != "kind"}
    if "evidence" in projected:
        projected["evidence"] = [
            {**entry, "text": detectable_evidence_text(entry["text"])}
            if isinstance(entry, dict) and isinstance(entry.get("text"), str) else entry
            for entry in projected["evidence"]
        ]
    return projected


def public_report(row: dict) -> dict:
    """Project a stored report row without modifying the canonical content."""
    return {**{key: value for key, value in row.items() if key != "kind"},
            "content": public_content(row["content"])}
