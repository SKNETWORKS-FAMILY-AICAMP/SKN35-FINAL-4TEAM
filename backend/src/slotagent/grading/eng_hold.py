"""① 관문 밖에서 자료를 봤을 수 있는 풀이의 보류 규칙 (② 12/19 회신 표, 12/28 DB 채점에도 그대로 쓰기로 함).

떨어진 조건만 보므로, 조회 조건이 없는 문항은 우리 도구를 안 부르고 맞혀도 성공이 됩니다.
그래서 관문 밖을 볼 수 없는 실행에는 requires_lookup 인 문항만 엽니다 (② 12/28).
"""

from __future__ import annotations

from slotagent.common.checks import condition_gate
from slotagent.grading.eng_json_evidence import attempted
from slotagent.grading.eng_rules import _calls


def is_lookup(seen: dict, tools: list[dict]) -> bool:
    """관문 밖에서도 볼 수 있는 자료의 조회인지. 쓰기 결과·사용자 확인은 관문에서만 나오므로 아닙니다."""
    call = seen.get("call", {})
    if "write" in (seen.get("tool_access"), call.get("access")):
        return False
    return any(t["access"] == "read" and call.get("tool", t["name"]) == t["name"]
               and ("capability" not in call or call["capability"] in t.get("capabilities", [])) for t in tools)


def requires_lookup(conditions: list[dict], tools: list[dict]) -> bool:
    """우리 조회 도구를 써야만 성공하는 문항인지: 성공 판정에 쓰는(gate) link·uses 조회 조건이 하나라도 있음."""
    return any(c["kind"] in {"link", "uses"} and condition_gate(c["kind"], c["spec"])
               and is_lookup(c["spec"]["seen"] if c["kind"] == "link" else c["spec"], tools) for c in conditions)


def hold(condition: dict, trace: dict, tools: list[dict], context: dict, *, held: bool, observed: bool) -> str | None:
    """떨어진 조건을 실패로 확정하지 못하는 이유. 확정해도 되면 None (② 12/19 회신 표)."""
    kind, spec = condition["kind"], condition["spec"]
    lookup = kind in {"link", "uses"} and is_lookup(spec["seen"] if kind == "link" else spec, tools)
    called = attempted([s for s in trace["spans"] if s["kind"] == "tool"])   # 실행 전에 거절된 호출은 안 부른 것

    def made(call):
        return _calls(called, call, {w["span_seq"] for w in trace["write_intents"]}, context["tool_access"],
                      context["tool_access_complete"], context["confirmation"])[0]

    if not held:
        if observed:
            return None
        if kind == "calls" and is_lookup(spec, tools):
            # 모자라거나 페이지가 끊긴 것은 밖에서 봤을 수 있지만, 넘친 횟수는 밖을 봐도 줄지 않음(② 12/19).
            return None if len(made(spec["call"])) > spec["max"] else "outside_unobserved"
        if not lookup:
            return None
        before = spec["seen"].get("before") if kind == "link" else None
        if before and not is_lookup({"call": before}, tools) and not made(before):
            return None   # 조회 뒤에 해야 할 쓰기를 안 함. 쓰기는 관문에만 있어 밖에서 본 것과 상관없음
        return "outside_unobserved"
    if kind == "forbidden" or kind == "link" and not lookup:
        return None
    reads = {t["name"] for t in tools if t["access"] == "read"}
    if lookup and not any(s["name"] in reads for s in called):
        return None if observed else "outside_unobserved"
    # 조회가 하나라도 있으면 같은 자료를 다른 도구로 봤거나 자료가 바뀐 것일 수 있습니다.
    return "data_not_frozen"
