"""읽기 전용 dev 비교 후보 (H3): 계획 → 조회 → 대조 → 필요하면 한 번만 재계획·재조회 → 제출.

조회 역할의 보고에는 실행기가 남긴 도구 기록을 붙입니다 (12/17: 모델이 근거 없이 답만 보고해 틀린 답이 그대로 제출됨).
재계획이 있었는지는 trace 의 executor 호출 수(agent.call)로, 이유는 replanner 가 낸 글로 확인합니다.
"""

import json

from run_pilot_1205 import PACK

PACK_RULES = (PACK / "practice/instructions.txt").read_text(encoding="utf-8")

ROLES = {
    "planner": {
        "tools": False,
        "instructions": (
            "요청을 읽고 확인할 사실, 필요한 근거, 조회 순서를 짧게 정리하세요. "
            "근거를 조회하기 전이므로 결론이나 식별자를 추측하지 마세요."
        ),
    },
    "executor": {
        "hand_over_tools": True,
        "instructions": PACK_RULES
        + "\n이 역할은 최종 답을 제출하지 않고 근거만 모읍니다. 계획에 따라 읽기 도구로 조회한 뒤 글로 보고하세요. "
        "조회마다 도구, 인자, 답의 근거가 되는 원문 값을 요약하지 말고 적고, 거절되거나 비어 있던 조회도 적으세요. "
        "이전 도구 기록에 있는 조회는 상태가 바뀌었는지 볼 때만 다시 부르세요. "
        "쓰기나 사용자 확인은 요청하지 마세요.",
    },
    "replanner": {
        "tools": False,
        "instructions": (
            "요청, 계획, 조회 보고를 대조해 답에 필요한 근거가 모두 모였는지 판단하세요. "
            "보고에 적힌 결론이 아니라 도구 기록의 원문으로 판단하세요. "
            "모였으면 decision 을 done, 빠졌거나 예상과 달라 더 조회해야 하면 replan 으로 하고 남은 조회를 적으세요. "
            '다른 글 없이 JSON 객체만 내세요: {"decision": "done" 또는 "replan", "reason": "이유", "next_steps": ["남은 조회"]}'
        ),
    },
    "finisher": {
        "tools": False,
        "instructions": PACK_RULES
        + "\n이 역할은 조회하지 않습니다. 받은 도구 기록의 원문을 근거로 답을 직접 확인하고, 보고의 결론이 원문과 다르면 원문을 따르세요. 문항 형식에 맞춰 submit_answer로 제출하세요.",
        "runtime": {"answer_tool": True, "require_tool_call": True},
    },
}


def _done(decision):
    try:
        return json.loads(decision).get("decision") == "done"
    except (ValueError, AttributeError):
        return False   # 형식이 깨진 판단은 완료로 보지 않음


def flow(prompt, ask):
    plan = ask("planner", prompt)
    reports = ask("executor", f"{prompt}\n\n조회 계획:\n{plan}", by="planner")
    decision = ask("replanner", f"요청:\n{prompt}\n\n계획:\n{plan}\n\n조회 보고:\n{reports}", by="executor")
    last = "replanner"
    if not _done(decision):
        more = ask("executor", f"{prompt}\n\n이전 조회 보고:\n{reports}\n\n고친 계획:\n{decision}", by="replanner")
        reports, last = f"{reports}\n\n재계획 뒤 조회 보고:\n{more}", "executor"
    return ask("finisher", f"{prompt}\n\n조회 보고:\n{reports}", by=last)
