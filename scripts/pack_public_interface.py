"""Apply public, answer-free task policy identically to reference and actual agent runs."""

import copy
import json


def apply_public_interface(snapshot, data):
    snapshot = copy.deepcopy(snapshot)
    interface = data.manifest.get("interface", {})
    if interface.get("policy_delivery") == "initial_context_and_tool":
        policy = data.call("get_policy", {})
        snapshot["instructions"] += "\n현재 업무의 공개 운영 규칙·제출 규격:\n" + json.dumps(policy, ensure_ascii=False)
    if interface.get("submission") == "submit_answer":
        snapshot["runtime"]["answer_tool"] = True
        snapshot["runtime"]["require_tool_call"] = True
        snapshot["instructions"] += "\n최종 결과는 공개 제출 규격에 맞는 객체를 submit_answer의 answer로 제출합니다. 업무 요청의 풀이 순서나 정답은 제공되지 않습니다."
    if interface.get("clarify_invalid_calls"):
        snapshot["runtime"]["clarify_invalid_calls"] = True
    return snapshot
