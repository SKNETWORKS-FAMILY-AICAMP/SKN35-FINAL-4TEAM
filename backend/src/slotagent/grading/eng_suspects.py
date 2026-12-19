"""① 실패한 시행에서 정해진 쓰기와 맞지 않는 승인 요청의 위치. 진단 전용이고 성공·실패 판정에는 쓰지 않습니다.

"승인 요청 내용이 쓰기 조건과 다름"만 뜻합니다. 실패 원인이나 실제로 잘못 썼다는 뜻이 아닙니다.
정답 쓰기에서 나온 정보이므로 held 시행에는 보이지 않습니다 (부르는 쪽이 막음).
"""

from __future__ import annotations

from slotagent.grading.eng_rules import RulePolicyRequired
from slotagent.grading.eng_writes import check_exact_writes

CONFIRM = "request_user_confirmation"


def _fits(ask: dict, action: dict, specs: list[dict], trace: dict, capabilities: dict) -> bool:
    """이 승인 내용 그대로 썼다면 정해진 쓰기 중 하나인가. 대상·내용을 채점과 같은 함수로 봅니다(횟수는 안 봄)."""
    span = {**ask, "name": action["tool_name"], "tool_args": action["arguments"],
            "attributes": {"write_status": "ok", "write_applied": True}}
    intent = {"span_seq": ask["seq"], "tool_name": action["tool_name"], "payload": action["arguments"],
              "in_rule_list": True, "user_confirmed": True}
    alone = {**trace, "spans": [span], "write_intents": [intent]}
    try:
        return any(not check_exact_writes(s, alone, capabilities)[1]["found"][0]["extra"] for s in specs)
    except RulePolicyRequired:
        return True   # 맞는지 정할 수 없으면 지목하지 않음


def wrong_approval(conditions: list[dict], values: dict, trace: dict, tool_capabilities: dict) -> int | None:
    """뒤에 같은 도구의 맞는 승인 요청으로 바로잡지 않은 첫 틀린 승인 요청의 span_seq. values 는 조건 번호별 판정."""
    specs = [c["spec"] for c in conditions
             if c["kind"] == "exact_writes" and c["spec"]["writes"] and values.get(c["seq"]) is False]
    wrong = {}   # 도구 이름 → 아직 바로잡지 않은 첫 요청
    for span in trace["spans"] if specs else ():
        action = (span.get("tool_args") or {}).get("action")
        if span["kind"] != "tool" or span["name"] != CONFIRM or span.get("error") or not isinstance(action, dict):
            continue
        name = action.get("tool_name")
        if not tool_capabilities.get(name) or not isinstance(action.get("arguments"), dict):
            continue
        if _fits(span, action, specs, trace, tool_capabilities):
            wrong.pop(name, None)
        else:
            wrong.setdefault(name, span["seq"])
    return min(wrong.values(), default=None)
